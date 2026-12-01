"""Signal-level visibility for the agent: probe internal signals over a cycle window, and list
the signals and instances of a module.

probe_signals reruns the run's own simulation (RTL + visible testbench) with a VCD dump that
is switched on only for the requested window. The dump comes from a separate top-level module,
`flowmedic_probe`, which never touches the RTL. Values are sampled at each cycle's check point
(the falling clock edge, where the testbenches check outputs), so "cycle N" matches the cycle
numbers in TEST ... FAIL lines. Dumps are cached per (sources, window) inside the run folder.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from flowmedic.checks import compile_sim, load_design
from flowmedic.config import ROOT, RUNS_DIR
from flowmedic.docker import run_in_container, to_container_path

MAX_WINDOW = 4000
MAX_ROWS = 200
MAX_SIGNALS = 8
SIGNAL_NAME = re.compile(r"^[A-Za-z_][\w$]*(\.[A-Za-z_][\w$]*)*$")
DEFAULT_PERIOD = 10


class ProbeError(ValueError):
    pass


def clock_period(tb_text: str) -> int:
    m = re.search(r"always\s+#(\d+)\s+clk\s*=\s*~\s*clk", tb_text)
    return 2 * int(m.group(1)) if m else DEFAULT_PERIOD


# ---------------------------------------------------------------- VCD

UNITS_PER_NS = {"s": 1e-9, "ms": 1e-6, "us": 1e-3, "ns": 1.0, "ps": 1e3, "fs": 1e6}


def vcd_units_per_ns(header: str) -> float:
    m = re.search(r"\$timescale\s+(\d+)\s*(s|ms|us|ns|ps|fs)\s+\$end", header)
    if not m:
        return 1.0
    return UNITS_PER_NS[m.group(2)] / int(m.group(1))


def pick_columns(ids: dict[str, str], wanted: list[str]) -> list[str]:
    """One column per requested name; when a name matches several scopes, prefer the one inside dut."""
    cols = []
    for w in wanted:
        matches = sorted((n for n in ids if n == w or n.endswith("." + w)), key=lambda n: (".dut." not in n, len(n)))
        if matches and matches[0] not in cols:
            cols.append(matches[0])
    return cols


def vcd_widths(header: str) -> dict[str, int]:
    """{vcd id: bit width} from the $var declarations."""
    return {m.group(2): int(m.group(1)) for m in re.finditer(r"\$var\s+\w+\s+(\d+)\s+(\S+)\s", header)}


def parse_vcd(text: str, wanted: list[str]) -> tuple[dict[str, str], list[tuple[int, str, str]], list[str]]:
    """Return ({full_name: id} for matching vars, [(time, id, value)], all_var_names)."""
    scopes: list[str] = []
    ids: dict[str, str] = {}
    names: list[str] = []
    header, _, body = text.partition("$enddefinitions")
    for tok in re.finditer(r"\$scope\s+\w+\s+(\S+)\s+\$end|\$upscope\s+\$end|\$var\s+\w+\s+\d+\s+(\S+)\s+(\S+)(?:\s+\[[^\]]*\])?\s+\$end",
                           header):
        if tok.group(1):
            scopes.append(tok.group(1))
        elif tok.group(0).startswith("$upscope"):
            scopes.pop()
        else:
            full = ".".join(scopes + [tok.group(3)])
            names.append(full)
            if any(full == w or full.endswith("." + w) for w in wanted):
                ids.setdefault(full, tok.group(2))
    wanted_ids = set(ids.values())
    changes: list[tuple[int, str, str]] = []
    t = 0
    for line in body.splitlines():
        line = line.strip()
        if not line or line.startswith("$"):
            continue
        if line[0] == "#":
            t = int(line[1:])
        elif line[0] in "bBrR":
            val, ident = line[1:].split()
            if ident in wanted_ids:
                changes.append((t, ident, val))
        elif line[0] in "01xXzZ" and line[1:] in wanted_ids:
            changes.append((t, line[1:], line[0]))
    return ids, changes, names


def _fmt(bits: str) -> str:
    if len(bits) == 1:
        return bits.lower()
    if re.search(r"[xXzZ]", bits):
        return bits.lower()
    return f"{int(bits, 2):x}"


# ---------------------------------------------------------------- probe

def _dump(workdir: Path, start: int, end: int, period: int) -> Path:
    """Run the visible simulation with a VCD window; cached by sources and window."""
    spec = load_design(workdir)
    flow_files = sorted(p for p in (workdir / "flow").glob("*") if p.is_file()) if (workdir / "flow").is_dir() else []
    sources = "".join((workdir / f).read_text() for f in [*spec.rtl, *spec.tb]) + \
        "".join(p.read_text() for p in flow_files)                   # the build config changes the design too
    key = hashlib.sha256(f"{sources}|{start}|{end}".encode()).hexdigest()[:16]
    if workdir.name == "work":
        out_dir = workdir.parent / "probe"                       # runs/<run_id>/probe
    else:
        out_dir = RUNS_DIR / "_probe" / workdir.relative_to(ROOT).as_posix().replace("/", "__")
    out_dir.mkdir(parents=True, exist_ok=True)
    vcd = out_dir / f"{key}.vcd"
    if vcd.exists():
        return vcd
    t0, t1 = max(0, start * period - period // 2), end * period + 1
    probe_v = out_dir / f"probe_{key}.v"
    probe_v.write_text(
        "`timescale 1ns/1ps\nmodule flowmedic_probe;\n    initial begin\n"
        f"        #{t0};\n        $dumpfile(\"{to_container_path(vcd.relative_to(ROOT))}\");\n"
        f"        $dumpvars(0, {spec.tb_top});\n        #{t1 - t0};\n        $dumpoff;\n    end\nendmodule\n")
    vvp = f"/tmp/flowmedic_probe_{uuid.uuid4().hex}.vvp"
    cwd = workdir.relative_to(ROOT).as_posix()
    # same build as the sim check (filelist order, defines, params), plus the dumper as a second root
    comp = compile_sim(workdir, [*spec.tb, to_container_path(probe_v.relative_to(ROOT))], spec.tb_top, vvp,
                       out_dir, 120, extra_roots=("flowmedic_probe",))
    if not comp.ok:
        raise ProbeError(f"simulation did not compile: {(comp.stdout + comp.stderr).strip()[:400]}")
    run_in_container(["vvp", "-n", vvp], cwd=cwd, timeout=180)
    run_in_container(["rm", "-f", vvp], cwd=".")
    if not vcd.exists():
        raise ProbeError("the simulation ended before the requested window (no waveform was dumped)")
    return vcd


def probe_values(workdir: str | Path, signals: list[str], start_cycle: int, end_cycle: int) -> dict:
    """Signal values per cycle in [start_cycle, end_cycle], as data: {columns, short, period, rows}
    where rows = [(cycle, [value per column])] only for cycles where something changed.
    Used by probe() (text for the agent) and the review UI's waveform strip."""
    wd = Path(workdir).resolve()
    signals = [s.strip() for s in signals if s and s.strip()]
    if not signals or len(signals) > MAX_SIGNALS:
        raise ProbeError(f"give 1 to {MAX_SIGNALS} signal names")
    bad = [s for s in signals if not SIGNAL_NAME.match(s)]
    if bad:
        raise ProbeError(f"invalid signal names: {bad} (use names like count or u_fifo.count)")
    start, end = int(start_cycle), int(end_cycle)
    if start < 0 or end < start or end - start > MAX_WINDOW:
        raise ProbeError(f"window must satisfy 0 <= start <= end and end - start <= {MAX_WINDOW}")
    spec = load_design(wd)
    period = clock_period("".join((wd / f).read_text() for f in spec.tb))
    vcd = _dump(wd, start, end, period)
    ids, changes, names = parse_vcd(vcd.read_text(errors="replace"), signals)
    if not ids:
        hint = [n for n in names if any(s.split(".")[-1] in n.split(".")[-1] for s in signals)][:10]
        raise ProbeError(f"no signal matches {signals}; similar names: {hint or 'none'} (try list_signals)")
    columns = pick_columns(ids, signals)
    scale = vcd_units_per_ns(vcd.read_text(errors="replace").partition("$enddefinitions")[0])
    current: dict[str, str] = {}
    rows: list[tuple[int, list[str]]] = []
    i = 0
    for cycle in range(start, end + 1):
        t = cycle * period * scale  # falling edge after `cycle` rising edges: where testbenches check
        while i < len(changes) and changes[i][0] <= t:
            current[changes[i][1]] = changes[i][2]
            i += 1
        vals = [_fmt(current.get(ids[c], "x")) for c in columns]
        if not rows or vals != rows[-1][1]:
            rows.append((cycle, vals))
    short = [c.split(".dut.", 1)[1] if ".dut." in c else c.split(".", 1)[-1] for c in columns]
    widths = vcd_widths(vcd.read_text(errors="replace").partition("$enddefinitions")[0])
    return {"columns": columns, "short": short, "period": period, "rows": rows, "start": start, "end": end,
            "widths": [widths.get(ids[c], 1) for c in columns],
            "vcd": vcd.relative_to(ROOT).as_posix() if vcd.is_relative_to(ROOT) else str(vcd)}


def probe(workdir: str | Path, signals: list[str], start_cycle: int, end_cycle: int,
          max_rows: int = 50) -> tuple[str, dict]:
    """Return (table text, data) of signal values per cycle in [start_cycle, end_cycle]."""
    max_rows = max(1, min(int(max_rows), MAX_ROWS))
    v = probe_values(workdir, signals, start_cycle, end_cycle)
    rows = v["rows"]
    lines = ["cycle | " + " | ".join(v["short"])]
    lines += [f"{cyc:5d} | " + " | ".join(vals) for cyc, vals in rows[:max_rows]]
    if len(rows) > max_rows:
        lines.append(f"... {len(rows) - max_rows} more rows with changes (narrow the window)")
    note = "rows are shown only when a value changes; values are hex, sampled where the testbench checks"
    return "\n".join(lines) + f"\n({note})", {"columns": v["columns"], "rows": len(rows), "period": v["period"]}


# ---------------------------------------------------------------- list_signals

DECL = re.compile(r"^\s*(input|output|inout|wire|reg|integer)\b\s*(?:wire|reg|signed\s*)*\s*(\[[^\]]*\])?\s*([^;]*)")
INST = re.compile(r"^\s*([A-Za-z_]\w*)\s*(?:#\s*\(.*?\))?\s+([A-Za-z_]\w*)\s*\(", re.DOTALL)


def list_signals(workdir: str | Path, module: str | None = None) -> str:
    """Ports, nets and instances of a module (or the list of modules when module is empty)."""
    wd = Path(workdir).resolve()
    spec = load_design(wd)
    modules: dict[str, tuple[str, str]] = {}
    for rel in spec.rtl:
        text = (wd / rel).read_text(errors="replace")
        for m in re.finditer(r"\bmodule\s+([A-Za-z_]\w*)(.*?)\bendmodule\b", text, re.DOTALL):
            modules[m.group(1)] = (rel, m.group(2))
    if not module:
        return "modules: " + ", ".join(f"{n} ({rel})" for n, (rel, _) in sorted(modules.items())) + \
               f"\ntop: {spec.top}"
    if module not in modules:
        raise ProbeError(f"no module {module!r}; modules: {', '.join(sorted(modules))}")
    rel, body = modules[module]
    decls, insts = [], []
    code = re.sub(r"/\*.*?\*/", "", body, flags=re.DOTALL)
    code = "\n".join(line.split("//")[0] for line in code.splitlines())
    for line in code.splitlines():
        m = DECL.match(line)
        if m:
            names = [n.strip().split("=")[0].strip() for n in m.group(3).split(",")]
            for n in filter(None, (re.sub(r"\[.*", "", n).strip() for n in names)):
                if re.match(r"^[A-Za-z_]\w*$", n):
                    decls.append(f"{m.group(1)} {m.group(2) or ''} {n}".replace("  ", " "))
    known = set(modules)
    for m in re.finditer(r"\b([A-Za-z_]\w*)\s*(#\s*\((?:[^()]|\([^()]*\))*\))?\s+([A-Za-z_]\w*)\s*\(", code):
        if m.group(1) in known:
            insts.append(f"{m.group(3)}: {m.group(1)}")
    out = [f"module {module} ({rel})", "instances: " + (", ".join(insts) or "none"), "signals:"]
    out += [f"  {d}" for d in decls[:200]]
    if len(decls) > 200:
        out.append(f"  ... {len(decls) - 200} more")
    return "\n".join(out)
