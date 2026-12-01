"""FlowMedic command line.

    flowmedic check designs/fifo
    flowmedic debug bench/dev/fifo_bug_003 [--model dev|main|<name>] [--auto-approve]
                    [--max-steps 12] [--no-cache] [--tools-mode mcp|direct] [--no-verify]
    flowmedic debug bench/dev/fifo_bug_003 --replay traces/demo.json [--speed 2]
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import typer
from rich.console import Console
from rich.prompt import Confirm

from flowmedic.agent.graph import CORE_TOOLS, DEFAULT_MAX_STEPS, FULL_TOOLS, GRAPH_TOOLS, MEMORY_TOOLS, run_case
from flowmedic.checks import run_all_checks
from flowmedic.config import ROOT, RUNS_DIR
from flowmedic.docker import DockerError, ensure_container
from flowmedic.events import Renderer

app = typer.Typer(add_completion=False, help="FlowMedic: an agent that debugs failed chip-design runs.")
console = Console()

FIXED_OUTCOMES = {"fixed"}


def _require_design(path: Path) -> None:
    if not (path / "design.yaml").exists():
        console.print(f"[red]{path} is not a design or case folder (no design.yaml).[/red]")
        raise typer.Exit(2)


def _require_docker() -> None:
    try:
        ensure_container()
    except DockerError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from exc


def _ask_engineer(state: dict) -> bool:
    return Confirm.ask("\n[bold]Approve this fix?[/bold]", console=console, default=False)


@app.command()
def check(
    path: Path = typer.Argument(..., help="Design or case folder (has design.yaml)"),
    last_run: bool = typer.Option(False, "--last-run", help="Check the latest agent working copy of this case"),
) -> None:
    """Run lint, simulation, and synthesis on a design. Exit code 1 if anything fails."""
    if last_run:
        runs = sorted(RUNS_DIR.glob(f"{path.name}-*/work"), key=lambda p: p.stat().st_mtime)
        if not runs:
            console.print(f"[red]No agent run found for {path.name} under runs/.[/red]")
            raise typer.Exit(2)
        path = runs[-1]
        console.print(f"Rerunning all checks on the agent's working copy {path.relative_to(ROOT)}:")
    _require_design(path)
    _require_docker()
    result = run_all_checks(path)
    checks = {"ok": result.ok}
    for r in (result.lint, result.sim, result.synth):
        checks[r.tool] = {"ok": r.ok, "summary": r.summary}
    Renderer(console).render({"type": "checks", "results": checks})
    for r in (result.lint, result.sim, result.synth):
        if not r.ok:
            console.print(f"\n[bold red]{r.tool}[/bold red] ({r.log_path})\n{r.summary}")
    raise typer.Exit(0 if result.ok else 1)


@app.command()
def debug(
    case_path: Path = typer.Argument(..., help="Case or design folder to debug"),
    model: str = typer.Option("dev", help="'dev', 'main', or an exact model name"),
    auto_approve: bool = typer.Option(False, "--auto-approve", help="Skip the y/n review (eval mode)"),
    max_steps: int = typer.Option(DEFAULT_MAX_STEPS, help="Max tool calls per investigation"),
    no_cache: bool = typer.Option(False, "--no-cache", help="Disable the development LLM response cache"),
    tools_mode: str = typer.Option("mcp", help="mcp (MCP server) or direct (function calls)"),
    no_verify: bool = typer.Option(False, "--no-verify", help="Apply the fix without rerunning checks"),
    memory: bool = typer.Option(False, "--memory", help="Also search past fixes (memory built from dev cases)"),
    no_retrieval: bool = typer.Option(False, "--no-retrieval", help="Disable docs lookup and past fixes"),
    graph: bool = typer.Option(False, "--graph", help="Also give the agent the design graph (query_design_graph)"),
    replay: Path = typer.Option(None, "--replay", help="Replay a recorded trace instead (no API, no Docker)"),
    speed: float = typer.Option(1.0, help="Replay speed multiplier (0 = no pauses)"),
) -> None:
    """Debug a failing design: investigate, diagnose, propose a fix, and verify it on a git branch."""
    if replay is not None:
        from flowmedic.replay import replay as run_replay
        if not replay.exists():
            console.print(f"[red]No trace at {replay}. Record one with `make record-demo`.[/red]")
            raise typer.Exit(2)
        done = run_replay(replay, speed=speed, console=console)
        console.print(f"[dim]replayed {replay} (recorded run; no API calls)[/dim]")
        raise typer.Exit(0 if done.get("outcome") else 1)
    _require_design(case_path)
    _require_docker()
    final = asyncio.run(run_case(
        case_path, model=model, auto_approve=auto_approve, max_steps=max_steps, cache=not no_cache,
        tools_mode=tools_mode, use_verify=not no_verify, approve=_ask_engineer,
        enabled_tools=(CORE_TOOLS if no_retrieval else MEMORY_TOOLS if memory else
                       GRAPH_TOOLS if graph else FULL_TOOLS),
    ))
    if final.get("run_dir"):
        console.print(f"[dim]run record: {final['run_dir']}/run.json[/dim]")
    if final.get("outcome") == "escalated":
        console.print("[bold yellow]Needs human review:[/bold yellow] the agent escalated instead of patching.")
        raise typer.Exit(3)
    raise typer.Exit(0 if final.get("outcome") in FIXED_OUTCOMES else 1)



@app.command()
def tool(
    name: str = typer.Argument(..., help="Tool name, e.g. run_sim, read_file, probe_signals"),
    path: Path = typer.Argument(..., help="Design or case folder (has design.yaml)"),
    args: str = typer.Argument("{}", help="Tool arguments as JSON, as the agent passed them"),
) -> None:
    """Run one agent tool by hand (the review UI's 'reproduce' commands use this)."""
    import json
    from flowmedic.tools import TOOLS
    if name not in TOOLS:
        console.print(f"[red]Unknown tool {name}. Choose from: {', '.join(TOOLS)}[/red]")
        raise typer.Exit(2)
    _require_design(path)
    result = TOOLS[name](path, **json.loads(args))
    console.print(f"[bold]{result.summary}[/bold]")
    if result.log_excerpt:
        console.print(result.log_excerpt, markup=False, highlight=False)
    raise typer.Exit(0 if result.ok else 1)


if __name__ == "__main__":
    app()
