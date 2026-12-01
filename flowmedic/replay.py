"""Replay a recorded run: re-render its events with realistic pacing, no API calls, no Docker.

    flowmedic debug <case> --replay traces/demo.json

A trace is a run's `events.jsonl` (one JSON event per line; a JSON list also works). The
same Renderer draws live runs and replays, so a replay looks like the live demo.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from rich.console import Console

from flowmedic.events import Renderer

MAX_GAP_S = 1.2      # never wait longer than this between two events
TOOL_GAP_S = 0.35    # minimum pause after tool results and node starts, so it reads like a live run


def load_trace(path: str | Path) -> list[dict[str, Any]]:
    text = Path(path).read_text().strip()
    if text.startswith("["):
        events = json.loads(text)
    else:
        events = [json.loads(line) for line in text.splitlines() if line.strip()]
    if not events or any("type" not in e for e in events):
        raise ValueError(f"{path} is not a FlowMedic trace (expected events with a 'type')")
    return events


def replay(path: str | Path, speed: float = 1.0, console: Console | None = None) -> dict[str, Any]:
    """Render every event of a trace. Returns the final `done` event (or {})."""
    events = load_trace(path)
    renderer = Renderer(console)
    prev_t = events[0].get("t", 0.0)
    done: dict[str, Any] = {}
    for e in events:
        gap = max(0.0, e.get("t", prev_t) - prev_t)
        if e["type"] in ("node_start", "tool_result"):
            gap = max(gap, TOOL_GAP_S)
        if speed > 0:
            time.sleep(min(gap, MAX_GAP_S) / speed)
        prev_t = e.get("t", prev_t)
        if e["type"] == "review" and e.get("decision") in ("approved", "auto-approved"):
            renderer.console.print("\n[bold]Approve this fix?[/bold] \\[y/n] (n): y   [dim](replayed)[/dim]")
            e = {**e, "decision": "approved"}
        renderer.render(e)
        if e["type"] == "done":
            done = e
    return done
