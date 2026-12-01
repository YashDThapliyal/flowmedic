"""One interface for the agent's tools, over MCP or direct function calls.

    tools = get_tools(workdir, mode="direct")      # LangChain tools, sync or async
    async with tool_session(workdir, mode="mcp") as tools:
        result = await tools[0].ainvoke({...})     # one MCP server process for the whole run

Both modes expose the same tool names and arguments, and every tool returns the
`ToolResult` as a JSON string. `enabled` limits which tools the agent sees (used by the
eval ablations, e.g. the agent without retrieval).
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Iterable, get_type_hints

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import create_model

from flowmedic import tools as tool_funcs
from flowmedic.config import ROOT

MODES = ("mcp", "direct")
SERVER_NAME = "eda-tools"


def _check(mode: str, enabled: Iterable[str] | None) -> set[str]:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
    names = set(enabled) if enabled is not None else set(tool_funcs.TOOLS)
    unknown = names - set(tool_funcs.TOOLS)
    if unknown:
        raise ValueError(f"Unknown tools: {sorted(unknown)}")
    return names


# ---------------------------------------------------------------- direct mode

def _direct_tool(name: str, fn, workdir: Path) -> StructuredTool:
    """Wrap tools.<name>(workdir, ...) as a LangChain tool whose arguments exclude workdir."""
    hints = get_type_hints(fn)
    fields: dict[str, Any] = {}
    for param in list(inspect.signature(fn).parameters.values())[1:]:  # skip workdir
        default = ... if param.default is inspect.Parameter.empty else param.default
        fields[param.name] = (hints[param.name], default)
    schema = create_model(f"{name}_args", **fields)

    def call(**kwargs: Any) -> str:
        return fn(workdir, **kwargs).model_dump_json()

    description = (inspect.getdoc(fn) or name).splitlines()[0]
    return StructuredTool.from_function(func=call, name=name, description=description, args_schema=schema)


def direct_tools(workdir: str | Path, enabled: Iterable[str] | None = None) -> list[BaseTool]:
    names = _check("direct", enabled)
    wd = Path(workdir).resolve()
    return [_direct_tool(n, f, wd) for n, f in tool_funcs.TOOLS.items() if n in names]


# ---------------------------------------------------------------- MCP mode

def _server_env() -> dict[str, str]:
    """Our environment minus make's internal variables (they trigger noisy warnings)."""
    return {k: v for k, v in os.environ.items() if not k.startswith("MAKE") and k not in ("MFLAGS", "MAKELEVEL")}


def server_connection(workdir: str | Path) -> dict[str, Any]:
    """How langchain-mcp-adapters starts our server: `python -m flowmedic.mcp_server` over stdio."""
    return {
        "transport": "stdio",
        "command": sys.executable,
        "args": ["-m", "flowmedic.mcp_server"],
        "env": {**_server_env(), "FLOWMEDIC_WORKDIR": str(Path(workdir).resolve())},
        "cwd": str(ROOT),
    }


def _client(workdir: str | Path):
    from langchain_mcp_adapters.client import MultiServerMCPClient
    return MultiServerMCPClient({SERVER_NAME: server_connection(workdir)})


def _keep(found: list[BaseTool], names: set[str]) -> list[BaseTool]:
    order = list(tool_funcs.TOOLS)
    return sorted((t for t in found if t.name in names), key=lambda t: order.index(t.name))


# ---------------------------------------------------------------- public API

def get_tools(workdir: str | Path, mode: str = "direct", enabled: Iterable[str] | None = None) -> list[BaseTool]:
    """LangChain tools for one run.

    In "mcp" mode the returned tools are async-only (use `ainvoke`) and each call starts a
    short-lived server; prefer `tool_session` for a whole run.
    """
    names = _check(mode, enabled)
    if mode == "direct":
        return direct_tools(workdir, names)
    return _keep(asyncio.run(_client(workdir).get_tools()), names)


@asynccontextmanager
async def tool_session(workdir: str | Path, mode: str = "direct",
                       enabled: Iterable[str] | None = None) -> AsyncIterator[list[BaseTool]]:
    """Tools for one run. In "mcp" mode a single server process lives for the whole block."""
    names = _check(mode, enabled)
    if mode == "direct":
        yield direct_tools(workdir, names)
        return
    from langchain_mcp_adapters.tools import load_mcp_tools
    async with _client(workdir).session(SERVER_NAME) as session:
        yield _keep(await load_mcp_tools(session), names)


def parse_tool_output(raw: Any) -> dict[str, Any]:
    """Normalize a tool's return value to the ToolResult dict.

    Direct tools return a JSON string; MCP tools return a list of content blocks
    (`[{"type": "text", "text": "<json>"}]`).
    """
    if isinstance(raw, list):
        raw = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in raw)
    if isinstance(raw, dict):
        return raw
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {"ok": False, "tool": "", "summary": str(raw)[:500], "log_excerpt": "", "full_log_path": "", "data": {}}
    return data if isinstance(data, dict) else {"ok": False, "summary": str(data)[:500]}
