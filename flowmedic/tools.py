"""The agent's tools: plain Python functions with structured results.

Every tool takes `workdir`, the run's working copy of one design (it holds `rtl/`, `tb/`,
and `design.yaml`). Tools are sandboxed to `workdir`: paths with `..`, absolute paths, and
symlinks that leave the folder are rejected. `tb/` is readable but never writable; the
only writable area is `rtl/` (see `check_writable`, used when patches are applied).

The MCP server (`mcp_server.py`) and the direct adapter (`tool_client.py`) both wrap these
functions, so the agent sees the same tools either way.
"""
from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from flowmedic import checks
from flowmedic.checks import CheckResult
from flowmedic.config import ROOT

MAX_EXCERPT_LINES = 60
EXCERPT_CONTEXT = 2
MAX_GREP_HITS = 50
MAX_READ_LINES = 400
SEARCH_DIRS = ("rtl", "tb", "flow")
WRITABLE_DIRS = ("rtl", "flow")   # tb/ (the spec) and design.yaml are read-only
NOT_AVAILABLE = "not available in this configuration"

# Lines worth showing the agent from a tool log.
INTERESTING = re.compile(
    r"%Error|%Warning|ERROR|Error|error:|Warning|TEST \S+ FAIL|TESTS FAILED|FATAL|"
    r"Latch inferred|conflicting|[Ll]oop|syntax|Timed out",
)


class ToolResult(BaseModel):
    ok: bool
    tool: str
    summary: str                           # one human-readable line
    log_excerpt: str = ""                  # the relevant part of the log (<= ~60 lines)
    full_log_path: str = ""                # repo-relative path to the full log
    data: dict[str, Any] = Field(default_factory=dict)


class SandboxError(ValueError):
    """A path tried to leave the run's working copy, or to write where it may not."""


# ---------------------------------------------------------------- sandbox

def resolve_in_workdir(workdir: str | Path, path: str) -> Path:
    """Resolve a workdir-relative path, rejecting anything that escapes the workdir."""
    root = Path(workdir).resolve()
    rel = Path(path)
    if rel.is_absolute():
        raise SandboxError(f"Use a path relative to the design folder, not {path}")
    if ".." in rel.parts:
        raise SandboxError(f"Path must not contain '..': {path}")
    full = (root / rel).resolve()
    if full != root and root not in full.parents:
        raise SandboxError(f"Path leaves the design folder: {path}")
    if ".git" in full.relative_to(root).parts:
        raise SandboxError(f"Path is inside .git: {path}")
    return full


def check_writable(workdir: str | Path, path: str) -> Path:
    """Only files under rtl/ and flow/ may be changed. tb/ (and everything else) is read-only."""
    full = resolve_in_workdir(workdir, path)
    rel = full.relative_to(Path(workdir).resolve())
    if not rel.parts or rel.parts[0] not in WRITABLE_DIRS:
        raise SandboxError(f"Only files under rtl/ or flow/ may be modified, not {path}")
    return full


def _error(tool: str, message: str) -> ToolResult:
    return ToolResult(ok=False, tool=tool, summary=message)


# ---------------------------------------------------------------- log handling

def log_dir_for(workdir: str | Path) -> Path:
    """runs/<run_id>/logs/ for a run copy at runs/<run_id>/work/; else the checks default."""
    wd = Path(workdir).resolve()
    if wd.name == "work":
        return wd.parent / "logs"
    return checks.default_log_dir(wd)


def make_excerpt(log: str, max_lines: int = MAX_EXCERPT_LINES, context: int = EXCERPT_CONTEXT) -> str:
    """Keep interesting lines (errors, warnings, failing tests) with a little context."""
    lines = log.splitlines()
    hits = [i for i, line in enumerate(lines) if INTERESTING.search(line)]
    if not hits:
        tail = lines[-min(len(lines), 20):]
        return "\n".join(tail)
    keep: list[int] = []
    for i in hits:
        for j in range(max(0, i - context), min(len(lines), i + context + 1)):
            if not keep or j > keep[-1]:
                keep.append(j)
    out: list[str] = []
    prev = -1
    for j in keep:
        if prev >= 0 and j != prev + 1:
            out.append("...")
        out.append(lines[j])
        prev = j
    if len(out) > max_lines:
        out = out[:max_lines] + [f"... ({len(out) - max_lines} more lines in the full log)"]
    return "\n".join(out)


def _from_check(tool: str, result: CheckResult, summary: str, data: dict[str, Any] | None = None) -> ToolResult:
    log = ROOT.joinpath(result.log_path).read_text() if result.log_path else ""
    return ToolResult(
        ok=result.ok,
        tool=tool,
        summary=summary,
        log_excerpt=make_excerpt(log),
        full_log_path=result.log_path,
        data={"exit_code": result.exit_code, **(data or {})},
    )


# ---------------------------------------------------------------- EDA tools

def run_lint(workdir: str | Path, file: str | None = None) -> ToolResult:
    """Lint the design (or one RTL file) with Verilator -Wall."""
    try:
        files = None
        if file is not None:
            resolve_in_workdir(workdir, file)
            rtl = checks.load_design(workdir).rtl
            if file not in rtl:
                return _error("run_lint", f"Can only lint the design's RTL files: {', '.join(rtl)}")
            files = [file]
        r = checks.run_lint(workdir, log_dir_for(workdir), files=files)
    except (SandboxError, FileNotFoundError, ValueError) as exc:
        return _error("run_lint", str(exc))
    first = r.summary.splitlines()[0] if r.summary else ""
    summary = "lint: clean" if r.ok else f"lint: failed - {first}"
    return _from_check("run_lint", r, summary)


def run_sim(workdir: str | Path, test: str | None = None) -> ToolResult:
    """Compile and simulate with Icarus: all tests, or just `test`."""
    try:
        if test is not None:
            names = checks.load_design(workdir).tests
            if test not in names:
                return _error("run_sim", f"Unknown test {test!r}. Tests: {', '.join(names)}")
        r = checks.run_sim(workdir, test=test, log_dir=log_dir_for(workdir))
    except (FileNotFoundError, ValueError) as exc:
        return _error("run_sim", str(exc))
    failed = [t for t in r.tests if not t.passed]
    if r.ok:
        summary = f"sim: all {len(r.tests)} tests passed"
    elif r.summary.startswith("Compile failed"):
        summary = "sim: compile failed - " + (r.summary.splitlines()[1:2] or [""])[0]
    else:
        summary = f"sim: {len(failed)} of {len(r.tests)} tests failed ({', '.join(t.name for t in failed)})"
    tests = [{"name": t.name, "passed": t.passed, "message": t.message} for t in r.tests]
    return _from_check("run_sim", r, summary, {"tests": tests})


def run_synth(workdir: str | Path) -> ToolResult:
    """Synthesize with Yosys; latches, multiple drivers, and loops count as failures."""
    try:
        r = checks.run_synth(workdir, log_dir_for(workdir))
    except (FileNotFoundError, ValueError) as exc:
        return _error("run_synth", str(exc))
    first = r.summary.splitlines()[0] if r.summary else ""
    summary = "synth: clean" if r.ok else f"synth: failed - {first}"
    return _from_check("run_synth", r, summary)


# ---------------------------------------------------------------- file tools

def read_file(workdir: str | Path, path: str, start_line: int | None = None,
              end_line: int | None = None) -> ToolResult:
    """Return numbered lines of a file in the design folder (1-based, inclusive range)."""
    try:
        full = resolve_in_workdir(workdir, path)
    except SandboxError as exc:
        return _error("read_file", str(exc))
    if not full.is_file():
        return _error("read_file", f"No such file: {path}")
    if full.is_symlink():
        return _error("read_file", f"Refusing to read a symlink: {path}")
    lines = full.read_text(errors="replace").splitlines()
    start = max(1, start_line or 1)
    end = min(len(lines), end_line or len(lines))
    if lines and (start > len(lines) or start > end):
        return _error("read_file", f"Empty range {start}-{end}: {path} has {len(lines)} lines")
    if end - start + 1 > MAX_READ_LINES:
        end = start + MAX_READ_LINES - 1
    numbered = "\n".join(f"{n:4d}| {lines[n - 1]}" for n in range(start, end + 1))
    return ToolResult(
        ok=True, tool="read_file",
        summary=f"read_file: {path} lines {start}-{end} of {len(lines)}",
        log_excerpt=numbered,
        data={"path": path, "start_line": start, "end_line": end, "total_lines": len(lines)},
    )


def _safe_files(root: Path, top: Path) -> list[Path]:
    """Regular files under `top`, skipping symlinks and anything that resolves outside `root`."""
    out = []
    for p in sorted(top.rglob("*")):
        rel = p.relative_to(root)
        if ".git" in rel.parts or p.is_symlink() or not p.is_file():
            continue
        if root not in p.resolve().parents:
            continue
        out.append(p)
    return out


def _design_files(workdir: str | Path) -> list[Path]:
    root = Path(workdir).resolve()
    files: list[Path] = []
    for d in SEARCH_DIRS:
        if (root / d).is_dir() and not (root / d).is_symlink():
            files.extend(_safe_files(root, root / d))
    return files


def grep_design(workdir: str | Path, pattern: str) -> ToolResult:
    """Regex search over rtl/, tb/ and flow/. Returns file:line:text hits (max 50)."""
    try:
        rx = re.compile(pattern)
    except re.error as exc:
        return _error("grep_design", f"Invalid regex {pattern!r}: {exc}")
    root = Path(workdir).resolve()
    hits: list[str] = []
    total = 0
    for f in _design_files(workdir):
        for n, line in enumerate(f.read_text(errors="replace").splitlines(), start=1):
            if rx.search(line):
                total += 1
                if len(hits) < MAX_GREP_HITS:
                    hits.append(f"{f.relative_to(root).as_posix()}:{n}:{line.rstrip()}")
    more = f" (showing first {MAX_GREP_HITS})" if total > MAX_GREP_HITS else ""
    return ToolResult(
        ok=True, tool="grep_design",
        summary=f"grep_design: {total} hits for {pattern!r}{more}",
        log_excerpt="\n".join(hits),
        data={"hits": hits, "total": total},
    )


def list_files(workdir: str | Path) -> ToolResult:
    """List the design's files with line counts (and whether the agent may edit them)."""
    root = Path(workdir).resolve()
    rows = []
    for f in _safe_files(root, root):
        rel = f.relative_to(root).as_posix()
        n = len(f.read_text(errors="replace").splitlines())
        writable = rel.split("/", 1)[0] in WRITABLE_DIRS
        rows.append({"path": rel, "lines": n, "writable": writable})
    text = "\n".join(f"{r['path']} ({r['lines']} lines{', editable' if r['writable'] else ', read-only'})"
                     for r in rows)
    return ToolResult(ok=True, tool="list_files", summary=f"list_files: {len(rows)} files",
                      log_excerpt=text, data={"files": rows})


# ---------------------------------------------------------------- later phases

def lookup_docs(workdir: str | Path, query: str, k: int = 4) -> ToolResult:
    """Search the knowledge base of Verilator/Icarus/Yosys messages and Verilog pitfalls."""
    from flowmedic import memory
    if not query.strip():
        return _error("lookup_docs", "query is empty")
    hits = memory.lookup_docs(query, k=max(1, min(int(k), 8)))
    text = "\n\n".join(f"[{h['source']} #{h['chunk']} score={h['score']}]\n{h['text']}" for h in hits)
    return ToolResult(ok=True, tool="lookup_docs",
                      summary=f"lookup_docs: {len(hits)} passages ({', '.join(h['source'] for h in hits)})",
                      log_excerpt=text, data={"hits": [{k_: h[k_] for k_ in ("source", "chunk", "score")} for h in hits]})


def search_past_fixes(workdir: str | Path, error_text: str, k: int = 3) -> ToolResult:
    """Find previously fixed bugs (dev split only) with a similar error. Never returns this case."""
    from flowmedic import memory
    if not error_text.strip():
        return _error("search_past_fixes", "error_text is empty")
    hits = memory.search_past_fixes(error_text, k=max(1, min(int(k), 5)),
                                    exclude_case=memory.case_id_from_workdir(workdir))
    if not hits:
        return ToolResult(ok=True, tool="search_past_fixes", summary="search_past_fixes: memory is empty")
    text = "\n\n".join(
        f"[past fix {i + 1}: design {h['design']}, {h['category']}, score={h['score']}]\n"
        f"error: {h['error_signature']}\nroot cause: {h['root_cause']}\nfix:\n{h['diff']}"
        for i, h in enumerate(hits))
    return ToolResult(ok=True, tool="search_past_fixes",
                      summary=f"search_past_fixes: {len(hits)} similar past fixes",
                      log_excerpt=text,
                      # data is for the run record and tests only; the model sees summary + excerpt
                      data={"hits": [{"case_id": h["case_id"], "design": h["design"], "score": h["score"]}
                                     for h in hits]})


def probe_signals(workdir: str | Path, signals: list[str], start_cycle: int, end_cycle: int,
                  max_rows: int = 50) -> ToolResult:
    """Rerun the simulation and show internal signal values (e.g. u_fifo.count) per cycle in a window."""
    from flowmedic import probe
    try:
        table, data = probe.probe(workdir, signals, start_cycle, end_cycle, max_rows)
    except probe.ProbeError as exc:
        return _error("probe_signals", f"probe_signals: {exc}")
    return ToolResult(ok=True, tool="probe_signals",
                      summary=f"probe_signals: {len(data['columns'])} signals, cycles {start_cycle}-{end_cycle}, "
                              f"{data['rows']} rows with changes",
                      log_excerpt=table, data=data)


def list_signals(workdir: str | Path, module: str = "") -> ToolResult:
    """List a module's ports, nets and instances (or all modules when module is empty)."""
    from flowmedic import probe
    try:
        text = probe.list_signals(workdir, module or None)
    except probe.ProbeError as exc:
        return _error("list_signals", f"list_signals: {exc}")
    return ToolResult(ok=True, tool="list_signals", summary=f"list_signals: {module or 'modules'}",
                      log_excerpt=text)


GRAPH_KINDS = ("drivers", "fanout", "users", "describe")


def query_design_graph(workdir: str | Path, kind: str, signal: str, depth: int = 2) -> ToolResult:
    """Ask the design graph about a signal across the module hierarchy (phase 9).

    kind: drivers (what feeds it), fanout (what it feeds), users (which modules use it),
    describe (width, kind, module, file:line, port aliases). Built from this case's own RTL;
    if that does not parse, the graph is unavailable (never the clean design)."""
    from flowmedic import design_graph as dg
    if kind not in GRAPH_KINDS:
        return _error("query_design_graph", f"kind must be one of {', '.join(GRAPH_KINDS)}")
    if not str(signal).strip():
        return _error("query_design_graph", "signal is empty")
    depth = max(1, min(int(depth), 4))
    try:
        graph = dg.load_graph(workdir)
        text = dg.query_text(graph, kind, signal, depth)
    except dg.GraphUnavailable as exc:
        return _error("query_design_graph", str(exc))
    except KeyError as exc:
        return _error("query_design_graph", f"query_design_graph: {exc.args[0]}")
    return ToolResult(ok=True, tool="query_design_graph",
                      summary=f"query_design_graph: {kind} {signal} ({graph.backend})",
                      log_excerpt=text, data={"backend": graph.backend, "kind": kind, "depth": depth})


def _guarded(fn):
    """Turn unexpected exceptions (Docker down, bad YAML, odd files) into a failed ToolResult."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs) -> ToolResult:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - reported to the agent, not swallowed
            return _error(fn.__name__, f"{fn.__name__} failed: {type(exc).__name__}: {exc}")
    return wrapper


# name -> function, in the order the agent sees them
TOOLS = {
    "run_lint": _guarded(run_lint),
    "run_sim": _guarded(run_sim),
    "run_synth": _guarded(run_synth),
    "read_file": _guarded(read_file),
    "grep_design": _guarded(grep_design),
    "list_files": _guarded(list_files),
    "lookup_docs": _guarded(lookup_docs),
    "search_past_fixes": _guarded(search_past_fixes),
    "probe_signals": _guarded(probe_signals),
    "list_signals": _guarded(list_signals),
    "query_design_graph": _guarded(query_design_graph),
}
