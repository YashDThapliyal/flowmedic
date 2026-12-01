"""All user-visible output goes through events.

An event is `{"type": ..., "t": seconds since start, ...data}`. `EventLog.emit` saves each
event to `runs/<run_id>/events.jsonl` and renders it with `Renderer`. Replay (phase 8)
reads the JSONL back and renders the same events, so a replay looks like the live run.

Event types: run_start, node_start, checks, plan, tool_call, tool_result, info,
diagnosis, diff, review, verify, done, error.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

NODE_TITLES = {
    "setup_run": "Set up run",
    "run_checks": "Run checks",
    "plan": "Plan",
    "investigate": "Investigate",
    "diagnose": "Diagnose",
    "propose_fix": "Propose fix",
    "human_review": "Engineer review",
    "verify": "Verify",
    "record": "Record",
}
CONFIDENCE_STYLE = {"high": "green", "medium": "yellow", "low": "red"}
MAX_ARG_CHARS = 80


def _mark(ok: bool) -> str:
    return "[green]✓[/green]" if ok else "[red]✗[/red]"


class Renderer:
    """Turns events into Rich terminal output. Used by live runs and by replay."""

    def __init__(self, console: Console | None = None):
        self.console = console or Console()

    def render(self, event: dict[str, Any]) -> None:
        handler = getattr(self, f"_{event['type']}", None)
        if handler:
            handler(event)

    def _run_start(self, e):
        self.console.rule(f"[bold]FlowMedic[/bold] debugging [cyan]{e['case_id']}[/cyan]")
        self.console.print(f"model [bold]{e['model']}[/bold] · tools via {e['tools_mode']} · run {e['run_id']}")

    def _node_start(self, e):
        title = NODE_TITLES.get(e["node"], e["node"])
        suffix = f" (attempt {e['attempt'] + 1})" if e.get("attempt") else ""
        self.console.print(f"\n[bold magenta]▶ {title}{suffix}[/bold magenta]")

    def _checks(self, e):
        table = Table(show_header=True, header_style="bold", box=None, padding=(0, 2))
        table.add_column("check")
        table.add_column("result")
        table.add_column("summary", overflow="fold")
        for name in ("lint", "sim", "synth"):
            c = e["results"][name]
            table.add_row(name, _mark(c["ok"]), c["summary"].splitlines()[0] if c["summary"] else "")
        self.console.print(table)

    def _plan(self, e):
        self.console.print(Panel(e["text"].strip(), title="plan", border_style="blue"))

    def _tool_call(self, e):
        args = ", ".join(f"{k}={json.dumps(v)}" for k, v in e["args"].items() if v is not None)
        if len(args) > MAX_ARG_CHARS:
            args = args[:MAX_ARG_CHARS] + "…"
        self.console.print(f"  [cyan]→ {e['tool']}[/cyan]({args})  [dim]step {e['step']}[/dim]")

    def _tool_result(self, e):
        self.console.print(f"    {_mark(e['ok'])} {e['summary']}")

    def _info(self, e):
        self.console.print(f"  [dim]{e['text']}[/dim]")

    def _diagnosis(self, e):
        d = e["diagnosis"]
        style = CONFIDENCE_STYLE.get(d.get("confidence", ""), "white")
        body = [f"[bold]{d.get('root_cause', '')}[/bold]",
                f"location: {d.get('file', '?')}:{d.get('line', '?')}   category: {d.get('category', '?')}   "
                f"confidence: [{style}]{d.get('confidence', '?')}[/{style}]",
                "evidence:"]
        body += [f"  • {ev}" for ev in d.get("evidence", [])]
        if d.get("action") == "escalate":
            body.append(f"[bold yellow]NEEDS HUMAN REVIEW[/bold yellow]: {d.get('escalation') or 'unspecified'} "
                        "(no patch proposed)")
        self.console.print(Panel("\n".join(body), title="diagnosis", border_style=style))

    def _diff(self, e):
        if e.get("error"):
            self.console.print(f"  [red]patch rejected:[/red] {e['error']}")
        if e.get("diff"):
            self.console.print(Syntax(e["diff"], "diff", theme="ansi_dark", word_wrap=True))

    def _review(self, e):
        decision = e["decision"]
        color = "green" if decision in ("approved", "auto-approved") else "red"
        self.console.print(f"  engineer review: [{color}]{decision}[/{color}]")

    def _verify(self, e):
        self.console.print(f"  branch [bold]{e.get('branch', '')}[/bold] commit {e.get('commit', '')[:10]}")
        if e.get("results"):
            self._checks(e)
        status = "[green]all checks pass[/green]" if e["ok"] else "[red]checks still failing[/red]"
        if e.get("skipped"):
            status = "[yellow]verify skipped (checks not rerun)[/yellow]"
        self.console.print(f"  {status}")

    def _done(self, e):
        outcome = e["outcome"]
        color = "green" if outcome == "fixed" else "yellow" if outcome in ("rejected", "unverified", "escalated") else "red"
        u = e.get("usage", {})
        cost = f"${u.get('cost_usd', 0):.4f}" + ("" if u.get("price_known", True) else " (est.)")
        self.console.rule(f"[{color}]{outcome}[/{color}]")
        self.console.print(
            f"tool calls {e.get('tool_calls', 0)} · LLM calls {u.get('llm_calls', 0)} · "
            f"tokens {u.get('input_tokens', 0)} in / {u.get('output_tokens', 0)} out · cost {cost} · "
            f"{e.get('wall_s', 0):.1f}s"
        )
        if e.get("reason"):
            self.console.print(f"[dim]{e['reason']}[/dim]")

    def _error(self, e):
        self.console.print(f"[bold red]error:[/bold red] {e['text']}")


class EventLog:
    """Saves events to a JSONL file and (unless quiet) renders them as they happen."""

    def __init__(self, path: Path | None = None, renderer: Renderer | None = None, quiet: bool = False):
        self.path = path
        self.renderer = None if quiet else (renderer or Renderer())
        self.events: list[dict[str, Any]] = []
        self._start = time.monotonic()

    def set_path(self, path: Path) -> None:
        """Set the file once the run folder exists; events emitted earlier are written then."""
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w") as f:
            for e in self.events:
                f.write(json.dumps(e, default=str) + "\n")

    def emit(self, type_: str, **data: Any) -> dict[str, Any]:
        event = {"type": type_, "t": round(time.monotonic() - self._start, 3), **data}
        self.events.append(event)
        if self.path is not None:
            with open(self.path, "a") as f:
                f.write(json.dumps(event, default=str) + "\n")
        if self.renderer:
            self.renderer.render(event)
        return event


def load_events(path: str | Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
