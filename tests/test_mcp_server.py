"""MCP server: starts over stdio, lists the tools, and runs them against the run's workdir."""
import asyncio
import subprocess
import sys

import pytest
from conftest import mutate

from flowmedic import tools
from flowmedic.config import ROOT
from flowmedic.tool_client import get_tools, parse_tool_output, tool_session

pytestmark = pytest.mark.docker


def test_server_module_lists_tools():
    out = subprocess.run([sys.executable, "-m", "flowmedic.mcp_server", "--list"],
                         cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == list(tools.TOOLS)


def test_mcp_session_lists_and_calls_run_lint(container, copy_design):
    wd = copy_design("counter")
    mutate(wd / "rtl/counter.v", "count <= count + 1'b1;", "count <= cuont + 1'b1;")

    async def go():
        async with tool_session(wd, mode="mcp") as ts:
            by_name = {t.name: t for t in ts}
            assert list(by_name) == list(tools.TOOLS)
            lint = parse_tool_output(await by_name["run_lint"].ainvoke({}))
            read = parse_tool_output(await by_name["read_file"].ainvoke({"path": "rtl/counter.v", "end_line": 3}))
            escape = parse_tool_output(await by_name["read_file"].ainvoke({"path": "../../../.env"}))
            return lint, read, escape

    lint, read, escape = asyncio.run(go())
    assert lint["tool"] == "run_lint" and lint["ok"] is False and "cuont" in lint["log_excerpt"]
    assert read["ok"] and read["log_excerpt"].startswith("   1| ")
    assert escape["ok"] is False


def test_mcp_get_tools_per_call_server(container, copy_design):
    wd = copy_design("pwm")
    ts = {t.name: t for t in get_tools(wd, mode="mcp", enabled=["run_synth", "list_files"])}
    assert set(ts) == {"run_synth", "list_files"}
    out = parse_tool_output(asyncio.run(ts["run_synth"].ainvoke({})))
    assert out["ok"] and out["summary"] == "synth: clean"


def test_server_without_workdir_returns_clear_error(monkeypatch):
    from flowmedic import mcp_server
    monkeypatch.delenv("FLOWMEDIC_WORKDIR", raising=False)
    out = mcp_server.run_lint()
    assert out["ok"] is False and "FLOWMEDIC_WORKDIR" in out["summary"]
