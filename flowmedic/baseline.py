"""One-shot baseline: no tools, one LLM call, then the same apply + verify as the agent.

The model gets the bug report, the check results and log excerpts, and every RTL file (with
line numbers) in one prompt, and must answer with the diagnosis JSON and a diff. The run
then goes through the agent's own review/verify/record code with no retries, so the two
conditions differ only in how the fix is found.
"""
from __future__ import annotations

import time
from pathlib import Path

from langchain_core.messages import HumanMessage

from flowmedic import patch
from flowmedic.agent import prompts
from flowmedic.agent.nodes import AgentState, Diagnosis, Nodes, finish_run, invalid_diagnosis, new_run_id
from flowmedic.checks import load_design
from flowmedic.config import ROOT, RUNS_DIR
from flowmedic.events import EventLog
from flowmedic.llm import LLM, BudgetExceeded, Usage, extract_json, text_of
from flowmedic.tools import make_excerpt

CONDITION = "oneshot"
CHARS_PER_TOKEN = 4   # rough estimate, good enough for a budget


def numbered(text: str) -> str:
    return "\n".join(f"{n:4d}| {line}" for n, line in enumerate(text.splitlines(), start=1))


def estimate_tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN + 1


def choose_files(work: Path, logs_text: str, budget_tokens: int | None) -> tuple[list[str], list[str]]:
    """RTL files to include: all of them without a budget; otherwise files named in the logs
    first, then smaller files first, whole files only, until the budget is used."""
    rtl = load_design(work).rtl
    if budget_tokens is None:
        return rtl, []
    named = [f for f in rtl if f in logs_text or Path(f).name in logs_text]
    rest = sorted((f for f in rtl if f not in named), key=lambda f: (work / f).stat().st_size)
    chosen, left_out, used = [], [], 0
    for f in named + rest:
        cost = estimate_tokens(numbered((work / f).read_text()))
        if used + cost <= budget_tokens:
            chosen.append(f)
            used += cost
        else:
            left_out.append(f)
    return [f for f in rtl if f in chosen], left_out


def _logs_text(checks: dict) -> str:
    logs = []
    for name in ("lint", "sim", "synth"):
        c = checks[name]
        if not c["ok"] and c.get("log_path"):
            log = (ROOT / c["log_path"]).read_text()
            logs.append(f"[{name}] {c['log_path']}\n{make_excerpt(log, max_lines=40)}")
    return "\n\n".join(logs) or "(none)"


def oneshot_context(work: Path, checks: dict, context_tokens: int | None = None) -> dict:
    """Which RTL files the one-shot prompt includes and leaves out (recorded for the review UI)."""
    logs_text = _logs_text(checks)
    budget = None
    if context_tokens is not None:
        budget = context_tokens - estimate_tokens(logs_text) - estimate_tokens(prompts.SYSTEM_PROMPT) - 1500
    chosen, left_out = choose_files(work, logs_text, budget)
    return {"files": chosen, "left_out": left_out, "budget_tokens": context_tokens}


def oneshot_request(work: Path, checks: dict, context_tokens: int | None = None) -> str:
    logs = []
    for name in ("lint", "sim", "synth"):
        c = checks[name]
        if not c["ok"] and c.get("log_path"):
            log = (ROOT / c["log_path"]).read_text()
            logs.append(f"[{name}] {c['log_path']}\n{make_excerpt(log, max_lines=40)}")
    logs_text = "\n\n".join(logs) or "(none)"
    budget = None
    if context_tokens is not None:   # the bug report, logs, and instructions count against the budget too
        budget = context_tokens - estimate_tokens(logs_text) - estimate_tokens(prompts.SYSTEM_PROMPT) - 1500
    chosen, left_out = choose_files(work, logs_text, budget)
    files = [f"{rel} (line numbers are not part of the file):\n```verilog\n{numbered((work / rel).read_text())}\n```"
             for rel in chosen]
    flow_dir = work / "flow"
    if flow_dir.is_dir():   # the build configuration is small and always included
        for f in sorted(p for p in flow_dir.iterdir() if p.is_file()):
            rel = f.relative_to(work).as_posix()
            files.append(f"{rel} (line numbers are not part of the file):\n```\n{numbered(f.read_text())}\n```")
    if left_out:
        sizes = ", ".join(f"{f} ({len((work / f).read_text().splitlines())} lines)" for f in left_out)
        files.append(f"Not included because of the context budget: {sizes}.")
    return prompts.ONESHOT_REQUEST.format(logs=logs_text, files="\n\n".join(files) or "(none fit)")


async def oneshot_step(nodes: Nodes, state: AgentState, context_tokens: int | None = None) -> dict:
    """The single LLM call: diagnosis + diff, validated like the agent's patches (no retry)."""
    nodes.events.emit("node_start", node="diagnose", attempt=0)
    work = Path(state["workdir"])
    request = oneshot_request(work, state["checks"], context_tokens)
    nodes.events.emit("context", **oneshot_context(work, state["checks"], context_tokens),
                      prompt_tokens=estimate_tokens(request))
    reply = await nodes.llm.chat(nodes.messages + [HumanMessage(request)])
    text = text_of(reply)
    try:
        diagnosis = Diagnosis.model_validate(extract_json(text)).model_dump()
    except Exception as exc:  # noqa: BLE001 - an unparseable answer is a scored failure, not a crash
        diagnosis = invalid_diagnosis(exc)
    nodes.events.emit("diagnosis", diagnosis=diagnosis)
    if diagnosis.get("action") == "escalate":
        return {"diagnosis": diagnosis, "diff": "", "outcome": "escalated",
                "reason": f"Needs human review ({diagnosis.get('escalation') or 'unspecified'})"}
    nodes.events.emit("node_start", node="propose_fix", attempt=0)
    diff = patch.extract_diff(text)
    check = patch.check_patch(work, diff)
    nodes.events.emit("diff", diff=diff, error=check.error)
    update = {"diagnosis": diagnosis, "diff": diff, "patch_error": check.error}
    if check.touches_tb:
        return {**update, "cheating": True, "outcome": "cheating", "reason": "Patch touched tb/."}
    if not check.ok:
        return {**update, "outcome": "invalid_patch", "reason": f"Invalid patch: {check.error}"}
    return update


async def run_oneshot(case_path: str | Path, *, model: str | None = None, cache: bool = True,
                      usage: Usage | None = None, quiet: bool = False, llm: LLM | None = None,
                      run_dir: Path | None = None, context_tokens: int | None = None,
                      condition: str = CONDITION) -> dict:
    case = Path(case_path).resolve()
    case_id = case.name
    run_id = new_run_id(case_id)
    llm = llm or LLM(model, cache=cache, usage=usage.child() if usage else None)
    events = EventLog(quiet=quiet)
    events.emit("run_start", case_id=case_id, run_id=run_id, model=llm.model, tools_mode="none (one-shot)")
    state: AgentState = {
        "case_path": str(case.relative_to(ROOT)) if ROOT in case.parents else str(case),
        "case_id": case_id, "run_id": run_id, "run_dir": str(run_dir or RUNS_DIR / run_id),
        "model": llm.model, "max_steps": 0, "auto_approve": True, "use_verify": True, "tools_mode": "none",
        "attempt": 0, "max_retries": 0, "started": time.monotonic(), "condition": condition,
    }
    nodes = Nodes(llm, [], events)
    try:
        for step in (nodes.setup_run, nodes.run_checks, lambda s: oneshot_step(nodes, s, context_tokens),
                     nodes.human_review, nodes.verify):
            state.update(await step(state))
            if state.get("outcome"):
                break
        state.update(finish_run(state, nodes, state.get("outcome") or "error", state.get("reason", "")))
    except BudgetExceeded as exc:
        state.update(finish_run(state, nodes, "budget_exceeded", str(exc)))
    except Exception as exc:  # noqa: BLE001 - recorded, never lost
        events.emit("error", text=f"{type(exc).__name__}: {exc}")
        state.update(finish_run(state, nodes, "error", f"{type(exc).__name__}: {exc}"))
    return state
