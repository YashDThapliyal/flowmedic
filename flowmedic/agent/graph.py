"""The debug loop as an explicit LangGraph graph.

    setup_run -> run_checks -> plan -> investigate -> diagnose -> propose_fix
              -> human_review -> verify -> record
    run_checks   -> record        (nothing failed)
    diagnose     -> record        (escalated: needs human review, no patch)
    propose_fix  -> record        (invalid patch, or it touched tb/)
    human_review -> record        (engineer rejected)
    verify       -> investigate   (checks still fail, attempts left)

`run_case` is the one entry point used by the CLI and the eval.
"""
from __future__ import annotations

import time
import traceback
from pathlib import Path
from typing import Callable, Iterable

from langgraph.graph import END, START, StateGraph

from flowmedic.agent.nodes import AgentState, Nodes, RunStopped, finish_run, new_run_id
from flowmedic.config import ROOT, RUNS_DIR
from flowmedic.events import EventLog
from flowmedic.llm import LLM, BudgetExceeded, Usage
from flowmedic.tool_client import tool_session

DEFAULT_MAX_STEPS = 12
# Tool sets (the eval conditions use these too):
CORE_TOOLS = ("run_lint", "run_sim", "run_synth", "read_file", "grep_design", "list_files")
PROBE_TOOLS = ("probe_signals", "list_signals")      # signal-level visibility (phase 11.3)
FULL_TOOLS = (*CORE_TOOLS, "lookup_docs", *PROBE_TOOLS)                       # the default agent
MEMORY_TOOLS = (*CORE_TOOLS, "lookup_docs", "search_past_fixes", *PROBE_TOOLS)  # plus past-fix memory
GRAPH_TOOLS = (*FULL_TOOLS, "query_design_graph")                             # plus the design graph (phase 9)
# (each tuple follows the order of tools.TOOLS, which is the order the model sees)


def innermost(exc: BaseException) -> BaseException:
    """The first real error inside (possibly nested) exception groups."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc


def _after_checks(state: AgentState) -> str:
    return "record" if state.get("outcome") else "plan"


def _after_diagnose(state: AgentState) -> str:
    return "record" if state.get("outcome") else "propose_fix"    # escalated: no patch


def _after_fix(state: AgentState) -> str:
    return "record" if state.get("outcome") else "human_review"


def _after_fix_verify_first(state: AgentState) -> str:
    return "record" if state.get("outcome") else "verify"


def _after_review(state: AgentState) -> str:
    return "record" if state.get("outcome") else "verify"


def _after_verify(state: AgentState) -> str:
    if state.get("outcome"):
        return "record"
    return "human_review" if state.get("verified") else "investigate"


def build_graph(nodes: Nodes):
    """Default: ... propose_fix -> human_review -> verify. With nodes.review_after_verify (the review
    UI): propose_fix -> verify (multi-seed) -> human_review, so the engineer approves a verified fix."""
    g = StateGraph(AgentState)
    for name in ("setup_run", "run_checks", "plan", "investigate", "diagnose", "propose_fix",
                 "human_review", "verify", "record"):
        g.add_node(name, getattr(nodes, name))
    g.add_edge(START, "setup_run")
    g.add_edge("setup_run", "run_checks")
    g.add_conditional_edges("run_checks", _after_checks, ["plan", "record"])
    g.add_edge("plan", "investigate")
    g.add_edge("investigate", "diagnose")
    g.add_conditional_edges("diagnose", _after_diagnose, ["propose_fix", "record"])
    if nodes.review_after_verify:
        g.add_conditional_edges("propose_fix", _after_fix_verify_first, ["verify", "record"])
        g.add_edge("human_review", "record")
        g.add_conditional_edges("verify", _after_verify, ["investigate", "human_review", "record"])
    else:
        g.add_conditional_edges("propose_fix", _after_fix, ["human_review", "record"])
        g.add_conditional_edges("human_review", _after_review, ["verify", "record"])
        g.add_conditional_edges("verify", _after_verify, ["investigate", "record"])
    g.add_edge("record", END)
    return g.compile()


async def run_case(
    case_path: str | Path,
    *,
    model: str | None = None,
    auto_approve: bool = False,
    max_steps: int = DEFAULT_MAX_STEPS,
    cache: bool = True,
    tools_mode: str = "mcp",
    use_verify: bool = True,
    enabled_tools: Iterable[str] | None = None,
    usage: Usage | None = None,
    quiet: bool = False,
    approve: Callable[[dict], bool] | None = None,
    llm: LLM | None = None,
    run_dir: Path | None = None,
    condition: str = "full",
    review_after_verify: bool = False,
    seeds: int = 1,
    case_max_usd: float | None = None,
    case_max_seconds: float | None = None,
    run_id: str | None = None,
) -> dict:
    """Debug one case end to end. Returns the final state (run.json has the full record)."""
    case = Path(case_path).resolve()
    if not (case / "design.yaml").exists():
        raise FileNotFoundError(f"{case_path} is not a case or design folder (no design.yaml)")
    case_id = case.name
    run_id = run_id or new_run_id(case_id)
    run_dir = run_dir or RUNS_DIR / run_id
    if llm is None:
        own = Usage(max_usd=case_max_usd, parent=usage) if (usage or case_max_usd) else None
        llm = LLM(model, cache=cache, usage=own)
    control = run_dir / "control.json"
    node_opts = {"control": control, "review_after_verify": review_after_verify, "seeds": seeds,
                 "max_seconds": case_max_seconds}
    events = EventLog(quiet=quiet)
    events.emit("run_start", case_id=case_id, run_id=run_id, model=llm.model, tools_mode=tools_mode, max_steps=max_steps)
    state: AgentState = {
        "case_path": str(case.relative_to(ROOT)) if ROOT in case.parents else str(case),
        "case_id": case_id, "run_id": run_id, "run_dir": str(run_dir), "model": llm.model,
        "max_steps": max_steps, "auto_approve": auto_approve, "use_verify": use_verify,
        "tools_mode": tools_mode, "attempt": 0, "started": time.monotonic(), "condition": condition,
    }
    names = list(enabled_tools) if enabled_tools is not None else list(CORE_TOOLS)
    final: dict = dict(state)
    nodes = Nodes(llm, [], events, approve=approve, **node_opts)   # replaced once the tool session is open
    try:
        async with tool_session(run_dir / "work", mode=tools_mode, enabled=names) as tools:
            nodes = Nodes(llm, tools, events, approve=approve, **node_opts)
            async for update in build_graph(nodes).astream(state, {"recursion_limit": 60}, stream_mode="values"):
                final = update
    except BaseException as exc:  # noqa: BLE001 - every run ends with a run.json, even on Ctrl-C
        root = innermost(exc)     # the MCP session's task group wraps errors in an ExceptionGroup
        if isinstance(root, BudgetExceeded):
            final.update(finish_run(final, nodes, "budget_exceeded", str(root)))
            return final
        if isinstance(root, RunStopped):
            final.update(finish_run(final, nodes, "stopped", str(root)))
            return final
        events.emit("error", text=f"{type(root).__name__}: {root}")
        final["error"] = traceback.format_exc()
        final.update(finish_run(final, nodes, "error", f"{type(root).__name__}: {root}"))
        if not isinstance(exc, Exception):
            raise
    return final
