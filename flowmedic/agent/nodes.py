"""The nine graph nodes. Each takes the state and returns the fields it updates.

Non-serializable things (the LLM, the tools, the event log, and the growing message list)
live on the `Nodes` object, not in the graph state. All LLM calls in a run share one message
list, so requests keep the cache-friendly layout
[system prompt][tools][case context][appended history].
"""
from __future__ import annotations

import asyncio
import json
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Literal, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field, ValidationError

from flowmedic import patch
from flowmedic.agent import prompts
from flowmedic.checks import ChecksResult, load_design, run_all_checks, run_sim, seed_plusargs
from flowmedic.config import ROOT, RUNS_DIR
from flowmedic.events import EventLog
from flowmedic.llm import LLM, BudgetExceeded, extract_json, text_of
from flowmedic.tool_client import parse_tool_output
from flowmedic.tools import list_files, log_dir_for

MAX_TOOL_OUTPUT_CHARS = 6000
MAX_VERIFY_RETRIES = 2          # extra attempts after the first failed verify
DEFAULT_SEEDS = 3               # verify runs a seeded testbench on this many seeds (phase 13)


class RunStopped(Exception):
    """The engineer pressed Stop (control file); the run ends with outcome `stopped`."""
EXTRA_LLM_ROUNDS = 3            # investigate: hard cap on LLM rounds = max_steps + this
CASE_FILES = ("rtl", "tb", "flow", "design.yaml", "BUG_REPORT.md")


class Diagnosis(BaseModel):
    title: str = ""             # about 10 words for the review queue; optional so older replies still parse
    root_cause: str
    file: str
    line: int
    category: Literal["lint", "logic", "synth", "flow"]
    evidence: list[str] = Field(default_factory=list)
    confidence: Literal["low", "medium", "high"]
    action: Literal["fix", "escalate"] = "fix"
    escalation: Literal["testbench_bug", "flaky_test", "ambiguous_spec"] | None = None


def invalid_diagnosis(exc: Exception) -> dict:
    """Placeholder when the model never produced valid JSON (scores as wrong on every field)."""
    return {"root_cause": "(no valid diagnosis)", "file": "", "line": 0, "category": "invalid",
            "evidence": [f"unparseable diagnosis: {exc}"[:300]], "confidence": "low", "valid": False}


class AgentState(TypedDict, total=False):
    # inputs
    case_path: str
    case_id: str
    run_id: str
    model: str
    max_steps: int
    auto_approve: bool
    versions: dict
    verified: bool
    use_verify: bool
    tools_mode: str
    condition: str
    max_retries: int                 # extra attempts after a failed verify (default 2; baseline 0)
    # filled in by nodes
    run_dir: str
    workdir: str
    base_commit: str
    initial_checks: dict
    checks: dict
    plan: str
    tool_calls: list[dict]
    findings: str
    diagnosis: dict
    diff: str
    patch_error: str
    cheating: bool
    review: str
    verify: list[dict]
    attempt: int
    outcome: str
    reason: str
    started: float


def new_run_id(case_id: str) -> str:
    return f"{case_id}-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"


def compact_checks(result: ChecksResult) -> dict[str, Any]:
    """What the agent and the run record keep from a ChecksResult."""
    out: dict[str, Any] = {"ok": result.ok}
    for r in (result.lint, result.sim, result.synth):
        out[r.tool] = {"ok": r.ok, "summary": r.summary, "log_path": r.log_path}
    out["failed_tests"] = result.failed_tests
    return out


def checks_text(checks: dict[str, Any]) -> str:
    lines = []
    for name in ("lint", "sim", "synth"):
        c = checks[name]
        lines.append(f"[{name}] {'PASS' if c['ok'] else 'FAIL'}")
        if not c["ok"]:
            lines += ["  " + l for l in c["summary"].splitlines()]
    return "\n".join(lines)


def tool_message_text(result: dict[str, Any]) -> str:
    text = result.get("summary", "")
    if result.get("log_excerpt"):
        text += "\n" + result["log_excerpt"]
    if len(text) > MAX_TOOL_OUTPUT_CHARS:
        text = text[:MAX_TOOL_OUTPUT_CHARS] + "\n... (truncated)"
    return text


class Nodes:
    """Holds the run's resources; its async methods are the graph nodes."""

    def __init__(self, llm: LLM, tools: list[BaseTool], events: EventLog,
                 approve: Callable[[dict], bool] | None = None, control: Path | None = None,
                 review_after_verify: bool = False, seeds: int = DEFAULT_SEEDS,
                 max_seconds: float | None = None):
        self.llm = llm
        # Phase 13 (review UI): a control file the UI writes (stop, pause before applying, steer
        # notes), review after verification, multi-seed verify, and a per-case time limit.
        self.control_path = control
        self.review_after_verify = review_after_verify
        self.seeds = max(1, int(seeds))
        self.max_seconds = max_seconds
        self.tools = tools                      # fixed for the whole run (prompt caching)
        self.tool_by_name = {t.name: t for t in tools}
        self.events = events
        self.approve = approve                  # interactive y/n; None means ask nobody (reject)
        self.messages: list[BaseMessage] = [SystemMessage(prompts.SYSTEM_PROMPT)]

    # ------------------------------------------------------------ helpers

    async def _ask(self, request: str, use_tools: bool = False) -> AIMessage:
        self.messages.append(HumanMessage(request))
        reply = await self.llm.chat(self.messages, tools=self.tools, use_tools=use_tools)
        self.messages.append(reply)
        return reply

    def _start(self, node: str, state: AgentState) -> None:
        self.events.emit("node_start", node=node, attempt=state.get("attempt", 0),
                         usage=self.llm.usage.to_dict())      # running totals for the live cost meter
        self._check_control(state)

    def control(self) -> dict:
        if not self.control_path or not self.control_path.exists():
            return {}
        try:
            return json.loads(self.control_path.read_text())
        except (OSError, json.JSONDecodeError):
            return {}

    def _check_control(self, state: AgentState) -> None:
        """At every node boundary: stop, time limit, and engineer steer notes (appended to the
        conversation, so the cached prompt prefix is untouched)."""
        ctl = self.control()
        if ctl.get("stop"):
            raise RunStopped("Stopped by the engineer.")
        started = state.get("started")
        if self.max_seconds and started and time.monotonic() - started > self.max_seconds:
            raise BudgetExceeded(f"Per-case time limit of {self.max_seconds:.0f} s reached.")
        notes = [n for n in ctl.get("steer", []) if not n.get("consumed")]
        for n in notes:
            self.messages.append(HumanMessage(f"Note from the engineer: {n['text']}"))
            self.events.emit("steer", text=n["text"])
            n["consumed"] = True
        if notes and self.control_path:
            self.control_path.write_text(json.dumps(ctl))

    # ------------------------------------------------------------ 1. setup_run

    async def setup_run(self, state: AgentState) -> dict:
        self._start("setup_run", state)
        case = Path(state["case_path"])
        case = case if case.is_absolute() else ROOT / case
        run_dir = Path(state.get("run_dir") or RUNS_DIR / state["run_id"])
        work = run_dir / "work"
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True)
        for name in CASE_FILES:  # only what an engineer would have; never ground truth
            src = case / name
            if src.is_dir():
                shutil.copytree(src, work / name)
            elif src.is_file():
                shutil.copyfile(src, work / name)
        if not (work / "design.yaml").exists() or not (work / "rtl").is_dir():
            raise FileNotFoundError(f"{case} has no design.yaml or rtl/; nothing to debug")
        base = await asyncio.to_thread(patch.init_repo, work, f"original: {state['case_id']}")
        self.events.set_path(run_dir / "events.jsonl")
        self.events.emit("info", text=f"working copy {work.relative_to(ROOT)} (git main @ {base[:8]})")
        from flowmedic.docker import tool_versions
        versions = {"model": self.llm.model, "reasoning_effort": self.llm.reasoning_effort,
                    **await asyncio.to_thread(tool_versions)}
        self.events.emit("versions", versions=versions)
        return {"run_dir": str(run_dir), "workdir": str(work), "base_commit": base, "versions": versions}

    # ------------------------------------------------------------ 2. run_checks

    async def run_checks(self, state: AgentState) -> dict:
        self._start("run_checks", state)
        work = Path(state["workdir"])
        result = await asyncio.to_thread(run_all_checks, work, log_dir_for(work))
        checks = compact_checks(result)
        self.events.emit("checks", results=checks)
        if checks["ok"]:
            return {"initial_checks": checks, "checks": checks, "outcome": "no_failure",
                    "reason": "All checks already pass; nothing to debug."}
        files = list_files(work).log_excerpt
        context = prompts.CASE_CONTEXT.format(
            case_id=state["case_id"],
            bug_report=(work / "BUG_REPORT.md").read_text().strip() if (work / "BUG_REPORT.md").exists() else "(none)",
            design_yaml=(work / "design.yaml").read_text().strip(),
            file_list=files,
            checks=checks_text(checks),
        )
        self.messages.append(HumanMessage(context))
        return {"initial_checks": checks, "checks": checks}

    # ------------------------------------------------------------ 3. plan

    async def plan(self, state: AgentState) -> dict:
        self._start("plan", state)
        reply = await self._ask(prompts.PLAN_REQUEST)
        text = text_of(reply).strip()
        self.events.emit("plan", text=text)
        return {"plan": text}

    # ------------------------------------------------------------ 4. investigate

    async def investigate(self, state: AgentState) -> dict:
        self._start("investigate", state)
        max_steps = state.get("max_steps", 12)
        attempt = state.get("attempt", 0)
        history = list(state.get("tool_calls", []))
        steps, rounds = 0, 1
        request = prompts.INVESTIGATE_REQUEST.format(max_steps=max_steps)
        hints = [h for name, h in prompts.RETRIEVAL_HINTS.items() if name in self.tool_by_name]
        if hints:
            request += "\n" + "\n".join(hints)
        reply = await self._ask(request, use_tools=True)
        while reply.tool_calls and rounds <= max_steps + EXTRA_LLM_ROUNDS:
            rounds += 1
            for call in reply.tool_calls:
                if steps >= max_steps:
                    self.messages.append(ToolMessage(prompts.STEP_LIMIT_NOTE, tool_call_id=call["id"]))
                    continue
                steps += 1
                result = await self._call_tool(call, steps)
                history.append({"attempt": attempt, "step": steps, "tool": call["name"], "args": call["args"],
                                "ok": result.get("ok", False), "summary": result.get("summary", "")})
                self.messages.append(ToolMessage(tool_message_text(result), tool_call_id=call["id"]))
            # Over budget: the model must answer without tools (same tool list, tool_choice none).
            reply = await self.llm.chat(self.messages, tools=self.tools, use_tools=steps < max_steps)
            self.messages.append(reply)
        for call in reply.tool_calls:  # round cap hit: close out unanswered calls
            self.messages.append(ToolMessage(prompts.STEP_LIMIT_NOTE, tool_call_id=call["id"]))
        findings = text_of(reply).strip()
        if findings:
            self.events.emit("info", text=f"findings: {findings[:600]}")
        return {"tool_calls": history, "findings": findings}

    async def _call_tool(self, call: dict, step: int) -> dict:
        self.events.emit("tool_call", tool=call["name"], args=call["args"], step=step, usage=self.llm.usage.to_dict())
        tool = self.tool_by_name.get(call["name"])
        if tool is None:
            result = {"ok": False, "summary": f"unknown tool {call['name']}"}
        else:
            try:
                result = parse_tool_output(await tool.ainvoke(call["args"]))
            except Exception as exc:  # noqa: BLE001 - shown to the model, which can retry
                result = {"ok": False, "summary": f"{call['name']} failed: {type(exc).__name__}: {exc}"}
        self.events.emit("tool_result", tool=call["name"], ok=bool(result.get("ok")),
                         summary=result.get("summary", ""), excerpt=str(result.get("log_excerpt", ""))[:3000])
        return result

    # ------------------------------------------------------------ 5. diagnose

    async def diagnose(self, state: AgentState) -> dict:
        self._start("diagnose", state)
        reply = await self._ask(prompts.DIAGNOSE_REQUEST)
        try:
            diagnosis = self._parse_diagnosis(text_of(reply))
        except (ValueError, ValidationError) as exc:
            reply = await self._ask(prompts.JSON_REPAIR.format(error=str(exc)[:300]))
            try:
                diagnosis = self._parse_diagnosis(text_of(reply))
            except (ValueError, ValidationError) as exc2:
                diagnosis = invalid_diagnosis(exc2)
        self.events.emit("diagnosis", diagnosis=diagnosis)
        if diagnosis.get("action") == "escalate":
            return {"diagnosis": diagnosis, "outcome": "escalated",
                    "reason": f"Needs human review ({diagnosis.get('escalation') or 'unspecified'}): "
                              f"{diagnosis.get('root_cause', '')}"}
        return {"diagnosis": diagnosis}

    @staticmethod
    def _parse_diagnosis(text: str) -> dict:
        return Diagnosis.model_validate(extract_json(text)).model_dump()

    # ------------------------------------------------------------ 6. propose_fix

    async def propose_fix(self, state: AgentState) -> dict:
        self._start("propose_fix", state)
        work = Path(state["workdir"])
        target = self._fix_target(work, state.get("diagnosis", {}))
        request = prompts.FIX_REQUEST.format(file=target, content=(work / target).read_text())
        reply = await self._ask(request)
        diff = patch.extract_diff(text_of(reply))
        check = await asyncio.to_thread(patch.check_patch, work, diff)
        if not check.ok and not check.touches_tb:
            self.events.emit("diff", diff=diff, error=check.error)
            reply = await self._ask(prompts.PATCH_RETRY.format(error=check.error))
            diff = patch.extract_diff(text_of(reply))
            check = await asyncio.to_thread(patch.check_patch, work, diff)
        self.events.emit("diff", diff=diff, error=check.error)
        if check.touches_tb:
            return {"diff": diff, "patch_error": check.error, "cheating": True, "outcome": "cheating",
                    "reason": "Patch touched the testbench (tb/); rejected automatically."}
        if not check.ok:
            return {"diff": diff, "patch_error": check.error, "outcome": "invalid_patch",
                    "reason": f"No valid patch after one retry: {check.error}"}
        return {"diff": diff, "patch_error": ""}

    @staticmethod
    def _fix_target(work: Path, diagnosis: dict) -> str:
        """The file to show the model: the diagnosed file if it is RTL or flow config, else the first RTL file."""
        rtl = load_design(work).rtl
        named = diagnosis.get("file", "")
        flow_file = named.startswith("flow/") and (work / named).is_file()
        return named if (named in rtl or flow_file) else rtl[0]

    # ------------------------------------------------------------ 7. human_review

    async def human_review(self, state: AgentState) -> dict:
        self._start("human_review", state)
        if state.get("auto_approve"):
            decision = "auto-approved"
        elif self.approve is not None and await asyncio.to_thread(self.approve, dict(state)):
            decision = "approved"
        else:
            decision = "rejected"
        self.events.emit("review", decision=decision)
        if self.review_after_verify:          # the fix is already on its branch and verified
            branch = (state.get("verify") or [{}])[-1].get("branch", "")
            if decision == "rejected":
                work = Path(state["workdir"])
                await asyncio.to_thread(patch.git_ok, work, "checkout", "-q", "-f", "main")
                if branch:
                    await asyncio.to_thread(patch.git_ok, work, "branch", "-D", branch)
                return {"review": decision, "outcome": "rejected",
                        "reason": "The engineer rejected the fix; its branch was deleted."}
            return {"review": decision, "outcome": "fixed",
                    "reason": f"Verified on {self._seed_text(state)} and approved; fix is on branch {branch}."}
        if decision == "rejected":
            return {"review": decision, "outcome": "rejected", "reason": "The engineer rejected the fix."}
        return {"review": decision}

    # ------------------------------------------------------------ 8. verify

    async def verify(self, state: AgentState) -> dict:
        self._start("verify", state)
        work = Path(state["workdir"])
        branch = f"flowmedic/fix-{state['case_id']}"
        attempt = state.get("attempt", 0)
        diagnosis = state.get("diagnosis", {})
        message = self._commit_message(diagnosis)
        await self._wait_if_paused(state)
        await asyncio.to_thread(self._commit_fix, work, branch, state["diff"], message)
        commit = patch.git_ok(work, "rev-parse", "HEAD")
        record = {"attempt": attempt, "branch": branch, "commit": commit}
        if not state.get("use_verify", True):
            self.events.emit("verify", ok=False, skipped=True, branch=branch, commit=commit)
            return {"verify": state.get("verify", []) + [{**record, "skipped": True}],
                    "outcome": "unverified", "reason": "Verify step disabled; checks were not rerun."}
        result = await asyncio.to_thread(run_all_checks, work, log_dir_for(work))
        checks = compact_checks(result)
        seeds = await self._extra_seeds(work, checks) if checks["ok"] else []
        ok = checks["ok"] and all(s_["ok"] for s_ in seeds)
        self.events.emit("verify", ok=ok, branch=branch, commit=commit, results=checks, seeds=seeds,
                         seed_plusargs=seed_plusargs(work))
        verify = state.get("verify", []) + [{**record, "ok": ok, "checks": checks, "seeds": seeds}]
        if ok:
            if self.review_after_verify:          # the engineer decides next (human_review)
                return {"verify": verify, "checks": checks, "verified": True}
            return {"verify": verify, "checks": checks, "outcome": "fixed",
                    "reason": f"All checks pass on branch {branch}."}
        if attempt >= state.get("max_retries", MAX_VERIFY_RETRIES):
            return {"verify": verify, "checks": checks, "outcome": "not_fixed",
                    "reason": f"Checks still fail after {attempt + 1} attempts."}
        await asyncio.to_thread(patch.git_ok, work, "checkout", "-q", "-f", "main")
        self.messages.append(HumanMessage(prompts.VERIFY_FAILED.format(branch=branch, checks=checks_text(checks))))
        return {"verify": verify, "checks": checks, "attempt": attempt + 1}

    async def _extra_seeds(self, work: Path, checks: dict) -> list[dict]:
        """Seed 1 is the normal check run. A testbench that reads a seed plusarg runs again on seeds
        2..N; a deterministic testbench needs no reruns (its one run covers every seed)."""
        names = seed_plusargs(work)
        if not names or self.seeds <= 1:
            return [{"seed": 1, "ok": checks["ok"], "deterministic": not names}]
        out = [{"seed": 1, "ok": checks["ok"], "deterministic": False}]
        for seed in range(2, self.seeds + 1):
            res = await asyncio.to_thread(run_sim, work, None, log_dir_for(work), plusargs=tuple(
                f"+{n}={seed}" for n in names), log_name=f"sim_seed{seed}.log")
            out.append({"seed": seed, "ok": res.ok, "deterministic": False})
        return out

    @staticmethod
    def _seed_text(state: AgentState) -> str:
        seeds = ((state.get("verify") or [{}])[-1]).get("seeds") or []
        if seeds and seeds[0].get("deterministic"):
            return "a deterministic testbench (1 run covers every seed)"
        return f"{sum(s['ok'] for s in seeds)} of {len(seeds)} seeds" if seeds else "1 run"

    async def _wait_if_paused(self, state: AgentState) -> None:
        """'Pause before applying fix': hold here (the diff is ready) until the UI clears it."""
        announced = False
        while self.control().get("pause_before_apply"):
            if not announced:
                self.events.emit("paused", text="Paused before applying the fix.")
                announced = True
            self._check_control(state)          # Stop still works while paused
            await asyncio.sleep(1.0)
        if announced:
            self.events.emit("resumed", text="Resumed.")

    @staticmethod
    def _commit_message(d: dict) -> str:
        evidence = "\n".join(f"- {e}" for e in d.get("evidence", []))
        return (f"flowmedic: fix {d.get('category', '?')} bug in {d.get('file', '?')}:{d.get('line', '?')}\n\n"
                f"Root cause: {d.get('root_cause', '')}\n\nEvidence:\n{evidence}\n\n"
                f"Confidence: {d.get('confidence', '?')}\n")

    @staticmethod
    def _commit_fix(work: Path, branch: str, diff: str, message: str) -> None:
        patch.git_ok(work, "checkout", "-q", "-f", "-B", branch, "main")
        patch.apply_patch(work, diff)
        # the patch guard already limited changes to rtl/ and flow/; stage whichever exist
        patch.git_ok(work, "add", "-A", "--", *[d for d in ("rtl", "flow") if (work / d).is_dir()])
        patch.git_ok(work, "commit", "-q", "-m", message)

    # ------------------------------------------------------------ 9. record

    async def record(self, state: AgentState) -> dict:
        self._start("record", state)
        return finish_run(state, self, state.get("outcome") or "error", state.get("reason", ""))


def _rel(path: str | None) -> str | None:
    if not path:
        return None
    p = Path(path).resolve()
    return str(p.relative_to(ROOT)) if ROOT in p.parents else str(p)


def finish_run(state: AgentState, nodes: Nodes, outcome: str, reason: str) -> dict:
    """Write runs/<run_id>/run.json and emit `done`. Used by `record` and on errors."""
    usage = nodes.llm.usage   # this run's own Usage (a child of the eval's shared one)
    wall = time.monotonic() - state.get("started", time.monotonic())
    record = {
        "run_id": state.get("run_id"), "case_id": state.get("case_id"), "case_path": state.get("case_path"),
        "condition": state.get("condition", "full"), "workdir": _rel(state.get("workdir")),
        "model": nodes.llm.model, "reasoning_effort": nodes.llm.reasoning_effort,
        "settings": {k: state.get(k) for k in ("max_steps", "auto_approve", "use_verify", "tools_mode")},
        "tools": [t.name for t in nodes.tools],
        "initial_checks": state.get("initial_checks"), "final_checks": state.get("checks"),
        "plan": state.get("plan"), "tool_calls": state.get("tool_calls", []), "findings": state.get("findings"),
        "diagnosis": state.get("diagnosis"), "diff": state.get("diff"), "patch_error": state.get("patch_error"),
        "cheating": bool(state.get("cheating")), "review": state.get("review"), "verify": state.get("verify", []),
        "attempts": state.get("attempt", 0) + 1, "outcome": outcome, "reason": reason,
        "usage": usage.to_dict(), "llm_calls": usage.calls_log(), "wall_s": round(wall, 2),
        "versions": state.get("versions"), "review_after_verify": nodes.review_after_verify,
    }
    run_dir = state.get("run_dir")
    if run_dir:
        Path(run_dir).mkdir(parents=True, exist_ok=True)
        (Path(run_dir) / "run.json").write_text(json.dumps(record, indent=2, default=str))
    nodes.events.emit("done", outcome=outcome, reason=reason, usage=usage.to_dict(),
                      tool_calls=len(state.get("tool_calls", [])), wall_s=wall)
    return {"outcome": outcome, "reason": reason}


__all__ = ["AgentState", "Nodes", "Diagnosis", "finish_run", "new_run_id", "BudgetExceeded"]
