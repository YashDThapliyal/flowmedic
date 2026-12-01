"""MCP server "eda-tools": exposes the tools in `flowmedic/tools.py` over MCP (stdio).

One server process per agent run. The run's working copy is passed in the environment:

    FLOWMEDIC_WORKDIR=runs/<run_id>/work python -m flowmedic.mcp_server

Each tool returns the `ToolResult` fields as a dict.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from flowmedic import tools
from flowmedic.config import ROOT

mcp = FastMCP("eda-tools", log_level="WARNING")


def _workdir() -> Path:
    value = os.environ.get("FLOWMEDIC_WORKDIR", "").strip()
    if not value:
        raise RuntimeError("Set FLOWMEDIC_WORKDIR to the run's design folder before starting the server.")
    path = Path(value)
    path = path if path.is_absolute() else ROOT / path
    if not (path / "design.yaml").exists():
        raise RuntimeError(f"FLOWMEDIC_WORKDIR={value} has no design.yaml")
    return path


def _call(name: str, *args) -> dict:
    """Run a tool against the configured workdir; configuration errors become a failed ToolResult."""
    try:
        workdir = _workdir()
    except RuntimeError as exc:
        return tools.ToolResult(ok=False, tool=name, summary=str(exc)).model_dump()
    return tools.TOOLS[name](workdir, *args).model_dump()


@mcp.tool()
def run_lint(file: str | None = None) -> dict:
    """Lint the design with Verilator -Wall. Optionally lint just one RTL file (e.g. "rtl/fifo.v")."""
    return _call("run_lint", file)


@mcp.tool()
def run_sim(test: str | None = None) -> dict:
    """Compile and run the testbench with Icarus Verilog. Optionally run a single test by name."""
    return _call("run_sim", test)


@mcp.tool()
def run_synth() -> dict:
    """Synthesize with Yosys. Latches, multiple drivers, and combinational loops are failures."""
    return _call("run_synth")


@mcp.tool()
def read_file(path: str, start_line: int | None = None, end_line: int | None = None) -> dict:
    """Read a file in the design folder (e.g. "rtl/fifo.v"), returned with line numbers."""
    return _call("read_file", path, start_line, end_line)


@mcp.tool()
def grep_design(pattern: str) -> dict:
    """Search rtl/, tb/ and flow/ with a Python regex. Returns file:line:text hits (max 50)."""
    return _call("grep_design", pattern)


@mcp.tool()
def list_files() -> dict:
    """List the files in the design folder, with line counts and whether they are editable."""
    return _call("list_files")


@mcp.tool()
def lookup_docs(query: str, k: int = 4) -> dict:
    """Search the knowledge base of Verilator/Icarus/Yosys messages and Verilog pitfalls."""
    return _call("lookup_docs", query, k)


@mcp.tool()
def search_past_fixes(error_text: str, k: int = 3) -> dict:
    """Find previously fixed bugs (from other designs/cases) with a similar error message."""
    return _call("search_past_fixes", error_text, k)


@mcp.tool()
def probe_signals(signals: list[str], start_cycle: int, end_cycle: int, max_rows: int = 50) -> dict:
    """Rerun the simulation and show internal signal values (e.g. "u_fifo.count") per cycle in a
    window. Cycles match the cycle numbers in TEST ... FAIL lines. Use list_signals to find names."""
    return _call("probe_signals", signals, start_cycle, end_cycle, max_rows)


@mcp.tool()
def list_signals(module: str = "") -> dict:
    """List a module's ports, nets and instances, or all modules when module is empty."""
    return _call("list_signals", module)


@mcp.tool()
def query_design_graph(kind: str, signal: str, depth: int = 2) -> dict:
    """Trace a signal through the design's netlist across module boundaries. kind: "drivers"
    (what feeds it, with source lines), "fanout" (what it feeds), "users" (modules using it), or
    "describe" (width, reg/wire/port, file:line, port aliases). Names may be hierarchical
    (e.g. "u_cpu.reg_pc") or a unique bare name. depth = hops to follow (1-4)."""
    return _call("query_design_graph", kind, signal, depth)


def main() -> None:
    names = [t.name for t in asyncio.run(mcp.list_tools())]
    if "--list" in sys.argv:
        print("\n".join(names))
        return
    # stdout carries the MCP protocol, so status goes to stderr (only when started by hand).
    if sys.stdin.isatty():
        print(f"eda-tools MCP server (stdio) tools: {', '.join(names)}", file=sys.stderr)
    if not os.environ.get("FLOWMEDIC_WORKDIR"):
        print("warning: FLOWMEDIC_WORKDIR is not set; tool calls will fail until it is.", file=sys.stderr)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
