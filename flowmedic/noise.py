"""Noisy-log variants (phase 11.5): realistic benign messages injected into tool logs.

Some benchmark cases are noisy copies of other cases. Their logs get many harmless lines
around the one real problem: waived lint warnings about real signals, informational
simulation monitor messages, and benign synthesis warnings. Pass/fail never changes; only
what the agent (or one-shot) has to read through.

Which cases are noisy lives in bench/noise.json (case_id -> seed), outside every case folder,
so the agent cannot see or edit it. The checks look the case up from the folder they run on:
runs/<case_id>-<date>-<time>-<hex>/work, or bench/<split>/<case_id>.
"""
from __future__ import annotations

import json
import random
import re
from functools import lru_cache
from pathlib import Path

from flowmedic.config import BENCH_DIR

NOISE_FILE = BENCH_DIR / "noise.json"
RUN_DIR = re.compile(r"^(?P<case>.+)-\d{8}-\d{6}-[0-9a-f]{4}$")
DECL = re.compile(r"^\s*(?:input|output|wire|reg)\b[^;]*?\b([A-Za-z_]\w*)\s*(?:[,;=)]|$)")
LINES = {"lint": 40, "sim": 30, "synth": 40}


@lru_cache(maxsize=1)
def _table(mtime: float) -> dict[str, int]:
    return json.loads(NOISE_FILE.read_text()) if NOISE_FILE.exists() else {}


def case_of(design_dir: Path) -> str:
    d = Path(design_dir).resolve()
    name = d.parent.name if d.name == "work" else d.name
    m = RUN_DIR.match(name)
    return m.group("case") if m else name


def seed_for(design_dir: Path) -> int | None:
    mtime = NOISE_FILE.stat().st_mtime if NOISE_FILE.exists() else 0.0
    return _table(mtime).get(case_of(design_dir))


def _signals(design_dir: Path, rtl: list[str]) -> list[tuple[str, int, str]]:
    """(file, line, name) of declared signals: the noise talks about real code."""
    out = []
    for f in rtl:
        p = Path(design_dir) / f
        if not p.is_file():
            continue
        for n, line in enumerate(p.read_text(errors="replace").splitlines(), start=1):
            m = DECL.match(line.split("//")[0])
            if m:
                out.append((f, n, m.group(1)))
    return out


def noise_lines(tool: str, seed: int, design_dir: Path, rtl: list[str]) -> list[str]:
    rng = random.Random(f"{seed}:{tool}")
    sigs = _signals(design_dir, rtl) or [(rtl[0] if rtl else "rtl/top.v", 1, "sig")]
    lines = []
    for _ in range(LINES[tool]):
        f, n, name = rng.choice(sigs)
        col = rng.randint(5, 30)
        if tool == "lint":
            lines.append(rng.choice([
                f"%Warning-UNUSEDSIGNAL: {f}:{n}:{col}: Bits of signal are not used: '{name}'[{rng.randint(1, 7)}:0] (waived: flow/waivers, debug visibility)",
                f"%Warning-WIDTHEXPAND: {f}:{n}:{col}: Operator ASSIGN expects {rng.choice([8, 16, 32])} bits on the Assign RHS, but Assign RHS's VARREF '{name}' generates {rng.choice([1, 4, 7])} bits. (waived: intentional zero extension)",
                f"%Info: {f}:{n}: '{name}' is in the clock domain of 'clk' (CDC report: no crossings)",
                f"%Warning-DECLFILENAME: {f}:1:8: Filename does not match MODULE name (waived: project convention)",
            ]))
        elif tool == "sim":
            lines.append(rng.choice([
                f"INFO: [monitor] cycle {rng.randint(1, 5000)}: {name} toggled",
                f"WARNING: [coverage] bin '{name}_corner_{rng.randint(0, 9)}' not hit (informational)",
                f"INFO: [perf] average latency {rng.randint(2, 9)}.{rng.randint(0, 9)} cycles over {rng.randint(10, 900)} samples",
                f"WARNING: [assert-off] check '{name}_stable' disabled during reset",
            ]))
        else:
            lines.append(rng.choice([
                f"Warning: Replacing memory \\{name} with list of registers. See {f}:{n}",
                f"Warning: Literal has a width of {rng.choice([33, 64])} bit (in {f}:{n}); truncated as intended.",
                f"Warning: Resizing cell port {name}.{rng.choice(['A', 'B', 'Y'])} from {rng.randint(9, 32)} bits to {rng.randint(1, 8)} bits (waived).",
                f"Warning: wire '\\{name}' is assigned in a block at {f}:{n}.{col}-{n}.{col + 20}. (benign, see flow/waivers)",
            ]))
    return lines


def add_noise(log: str, tool: str, design_dir: Path, rtl: list[str]) -> str:
    """Interleave benign lines through a log (deterministic per case and tool)."""
    seed = seed_for(design_dir)
    if seed is None or tool not in LINES:
        return log
    extra = noise_lines(tool, seed, design_dir, rtl)
    lines = log.splitlines()
    rng = random.Random(f"{seed}:{tool}:pos")
    for item in extra:
        lines.insert(rng.randint(0, len(lines)), item)
    return "\n".join(lines) + ("\n" if log.endswith("\n") else "")


def noise_locations(seed: int, design_dir: Path, rtl: list[str]) -> list[dict]:
    """file:line places the noise mentions (used to score "chased the noise")."""
    seen = []
    for tool in LINES:
        for line in noise_lines(tool, seed, design_dir, rtl):
            for f, n in re.findall(r"(rtl/[\w./]+):(\d+)", line):
                loc = {"file": f, "line": int(n)}
                if loc not in seen:
                    seen.append(loc)
    return seen
