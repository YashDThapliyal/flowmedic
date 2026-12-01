"""Live runs started from the UI: the agent runs in the server process, verifies before review,
and waits for the engineer's decision (approve / reject / escalate) from the UI.

Steering goes through runs/<run_id>/control.json, which the agent reads at every node boundary:
{"stop": bool, "pause_before_apply": bool, "steer": [{"text": ..., "consumed": bool}]}.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path

from flowmedic.agent.graph import FULL_TOOLS, run_case
from flowmedic.agent.nodes import new_run_id
from flowmedic.config import RUNS_DIR, get_settings
from flowmedic.server.data import CASE_DIRS, Forbidden, cases, events_or_empty, record_from_events, safe_path

DEFAULT_CASE_MAX_USD = 0.50
DEFAULT_CASE_MAX_SECONDS = 900
DEFAULT_SEEDS = 3


@dataclass
class LiveRun:
    run_id: str
    case_id: str
    awaiting_review: bool = False
    decision: str | None = None
    decided: threading.Event = field(default_factory=threading.Event)
    task: asyncio.Task | None = None
    restored: bool = False          # rebuilt from its run folder after a server restart (no agent task)


class LiveRuns:
    def __init__(self) -> None:
        self.runs: dict[str, LiveRun] = {}

    def get(self, run_id: str) -> LiveRun | None:
        return self.runs.get(run_id)

    def restore(self) -> list[str]:
        """Rebuild the live runs that were waiting at review when the server stopped.

        A live run has control.json; one waiting at review has reached the human_review node and has
        no review event, review.json or run.json yet. The fix is already committed on its branch and
        verified (live runs verify before review), so the review gate can judge it from the saved
        events, and a decision finishes the run on disk (`_finish_on_disk`)."""
        found = []
        if not RUNS_DIR.exists():
            return found
        for d in RUNS_DIR.iterdir():
            if (not d.is_dir() or d.name.startswith(("_", ".")) or d.name in self.runs or not (d / "control.json").exists()
                    or (d / "run.json").exists() or (d / "review.json").exists()):
                continue
            ev = events_or_empty(d.name)
            nodes = [e.get("node") for e in ev if e.get("type") == "node_start"]
            if not nodes or nodes[-1] != "human_review" or any(e.get("type") in ("review", "done") for e in ev):
                continue
            case_id = next((e.get("case_id") for e in ev if e.get("type") == "run_start"), "") or ""
            self.runs[d.name] = LiveRun(d.name, case_id, awaiting_review=True, restored=True)
            found.append(d.name)
        return found

    def start(self, case_id: str, model: str = "dev", seeds: int = DEFAULT_SEEDS) -> str:
        info = cases().get(case_id)
        if not info:
            raise Forbidden("unknown case")
        case = safe_path(CASE_DIRS[info["split"]] / case_id, list(CASE_DIRS.values()))
        run_id = new_run_id(case_id)
        live = LiveRun(run_id, case_id)
        self.runs[run_id] = live
        (RUNS_DIR / run_id).mkdir(parents=True, exist_ok=True)
        (RUNS_DIR / run_id / "control.json").write_text(json.dumps({"stop": False, "pause_before_apply": False,
                                                                    "steer": []}))

        def approve(state: dict) -> bool:
            live.awaiting_review = True
            live.decided.wait()
            live.awaiting_review = False
            return live.decision == "approve"

        live.task = asyncio.get_event_loop().create_task(run_case(
            case, model=model, auto_approve=False, cache=False, quiet=True, enabled_tools=FULL_TOOLS,
            approve=approve, review_after_verify=True, seeds=seeds, run_id=run_id, run_dir=RUNS_DIR / run_id,
            case_max_usd=min(DEFAULT_CASE_MAX_USD, get_settings().max_usd), case_max_seconds=DEFAULT_CASE_MAX_SECONDS,
            condition="live"))
        return run_id

    def decide(self, run_id: str, decision: str, note: str = "") -> None:
        live = self.runs.get(run_id)
        if not live or not live.awaiting_review:
            raise Forbidden("this run is not waiting for a review")
        if decision not in ("approve", "reject", "escalate"):
            raise Forbidden("bad decision")
        live.decision = decision
        (RUNS_DIR / run_id / "review.json").write_text(json.dumps({"decision": decision, "note": note}))
        if live.restored:
            _finish_on_disk(run_id, decision)
            live.awaiting_review = False
        live.decided.set()


def _finish_on_disk(run_id: str, decision: str) -> None:
    """Finish a restored run the way the agent's human_review and record nodes would have:
    approve keeps the verified fix on its branch; reject or escalate deletes the branch."""
    run = RUNS_DIR / run_id
    ev = events_or_empty(run_id)
    rec = record_from_events(ev)
    t = float(ev[-1].get("t", 0)) if ev else 0.0
    branch = ((rec.get("verify") or [{}])[-1] or {}).get("branch", "")
    agent_decision = "approved" if decision == "approve" else "rejected"
    if decision == "approve":
        outcome, reason = "fixed", f"Verified and approved; fix is on branch {branch}."
    else:
        work = run / "work"
        if branch and (work / ".git").exists():
            subprocess.run(["git", "-C", str(work), "checkout", "-q", "-f", "main"], capture_output=True)
            subprocess.run(["git", "-C", str(work), "branch", "-D", branch], capture_output=True)
        outcome, reason = "rejected", "The engineer rejected the fix; its branch was deleted."
    done = {"type": "done", "t": t + 0.002, "outcome": outcome, "reason": reason, "usage": rec.get("usage") or {},
            "tool_calls": len(rec.get("tool_calls") or []), "wall_s": t}
    with open(run / "events.jsonl", "a") as f:
        f.write(json.dumps({"type": "review", "t": t + 0.001, "decision": agent_decision}) + "\n")
        f.write(json.dumps(done) + "\n")
    record = {**rec, "run_id": run_id, "condition": "live", "review": agent_decision, "outcome": outcome,
              "reason": reason, "review_after_verify": True, "restored_after_restart": True}
    (run / "run.json").write_text(json.dumps(record, indent=2, default=str))


def control(run_id: str, change: dict) -> dict:
    """Update the control record: stop, pause_before_apply, or a steer note."""
    path = RUNS_DIR / run_id / "control.json"
    ctl = json.loads(path.read_text()) if path.exists() else {"steer": []}
    if "stop" in change:
        ctl["stop"] = bool(change["stop"])
    if "pause_before_apply" in change:
        ctl["pause_before_apply"] = bool(change["pause_before_apply"])
    text = str(change.get("steer", "")).strip()
    if text:
        ctl.setdefault("steer", []).append({"text": text[:500], "consumed": False})
    Path(path).write_text(json.dumps(ctl))
    return ctl
