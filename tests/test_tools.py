"""Agent tools: structured results on clean and broken designs, and the sandbox."""
import json
from pathlib import Path

import pytest
from conftest import mutate

from flowmedic import tools
from flowmedic.tool_client import direct_tools, get_tools, parse_tool_output
from flowmedic.tools import SandboxError, check_writable, make_excerpt, resolve_in_workdir

pytestmark = pytest.mark.docker


# ---------------------------------------------------------------- EDA tools

def test_lint_clean_and_broken(container, copy_design):
    wd = copy_design("counter")
    clean = tools.run_lint(wd)
    assert clean.ok and clean.summary == "lint: clean"
    assert clean.full_log_path.endswith("logs/lint.log")
    assert Path(wd).parent.joinpath("logs", "lint.log").exists()  # runs/<id>/logs/

    mutate(wd / "rtl/counter.v", "count <= count + 1'b1;", "count <= cuont + 1'b1;")
    broken = tools.run_lint(wd)
    assert not broken.ok
    assert broken.summary.startswith("lint: failed")
    assert "cuont" in broken.log_excerpt
    assert broken.data["exit_code"] != 0


def test_lint_single_file(container, copy_design):
    wd = copy_design("fifo")
    assert tools.run_lint(wd, "rtl/fifo.v").ok
    for bad in ("../../etc/passwd", "-Wno-fatal", "+incdir+/work/bench", "tb/fifo_tb.v"):
        r = tools.run_lint(wd, bad)
        assert not r.ok and "exit_code" not in r.data   # rejected before running verilator


def test_sim_rejects_unknown_test(copy_design):
    wd = copy_design("fifo")
    r = tools.run_sim(wd, test="x/../../../escape")
    assert not r.ok and "Unknown test" in r.summary


def test_tool_errors_become_results(copy_design):
    wd = copy_design("fifo")
    (wd / "design.yaml").write_text("name: [unclosed")
    r = tools.TOOLS["run_synth"](wd)
    assert r.ok is False and "failed" in r.summary


def test_read_file_empty_range(copy_design):
    wd = copy_design("counter")
    assert not tools.read_file(wd, "rtl/counter.v", 500, 600).ok
    assert not tools.read_file(wd, "rtl/counter.v", 10, 5).ok


def test_sim_clean_and_broken(container, copy_design):
    wd = copy_design("fifo")
    clean = tools.run_sim(wd)
    assert clean.ok and clean.summary == "sim: all 8 tests passed"

    mutate(wd / "rtl/fifo.v", "assign full  = (count == DEPTH_V);", "assign full  = (count >= DEPTH_V - 1'b1);")
    broken = tools.run_sim(wd)
    assert not broken.ok
    assert broken.summary.startswith("sim: ") and "full_flag" in broken.summary
    assert "TEST full_flag FAIL" in broken.log_excerpt
    failed = [t for t in broken.data["tests"] if not t["passed"]]
    assert failed and all(t["message"] for t in failed)


def test_sim_single_test(container, copy_design):
    wd = copy_design("alu")
    r = tools.run_sim(wd, test="shifts")
    assert r.ok and r.summary == "sim: all 1 tests passed"
    assert [t["name"] for t in r.data["tests"]] == ["shifts"]


def test_sim_compile_error(container, copy_design):
    wd = copy_design("alu")
    mutate(wd / "rtl/alu.v", "endmodule", "")
    r = tools.run_sim(wd)
    assert not r.ok and r.summary.startswith("sim: compile failed")


def test_synth_clean_and_latch(container, copy_design):
    wd = copy_design("traffic_fsm")
    assert tools.run_synth(wd).ok
    mutate(wd / "rtl/traffic_fsm.v", "        ns_light = RED;\n        ew_light = RED;\n", "")
    mutate(wd / "rtl/traffic_fsm.v", "            default: begin ns_light = RED; ew_light = RED; end\n", "")
    r = tools.run_synth(wd)
    assert not r.ok and "latch" in r.summary
    assert "Latch inferred" in r.log_excerpt


# ---------------------------------------------------------------- file tools

def test_read_file_numbered_and_range(copy_design):
    wd = copy_design("counter")
    r = tools.read_file(wd, "rtl/counter.v", 2, 4)
    assert r.ok
    lines = r.log_excerpt.splitlines()
    assert len(lines) == 3 and lines[0].startswith("   2| ")
    assert r.data["total_lines"] > 10
    assert tools.read_file(wd, "tb/counter_tb.v").ok          # tb/ is readable
    assert not tools.read_file(wd, "rtl/missing.v").ok


def test_grep_design(copy_design):
    wd = copy_design("fifo")
    r = tools.grep_design(wd, r"wr_ptr\s*<=")
    assert r.ok and r.data["total"] >= 2
    assert all(h.startswith("rtl/fifo.v:") for h in r.data["hits"])
    assert any(h.startswith("tb/") for h in tools.grep_design(wd, "full_flag").data["hits"])
    assert not tools.grep_design(wd, "(unclosed").ok


def test_grep_caps_hits(copy_design):
    wd = copy_design("alu")
    r = tools.grep_design(wd, ".")
    assert r.data["total"] > tools.MAX_GREP_HITS
    assert len(r.data["hits"]) == tools.MAX_GREP_HITS


def test_list_files_marks_writable(copy_design):
    wd = copy_design("pwm")
    files = {f["path"]: f for f in tools.list_files(wd).data["files"]}
    assert files["rtl/pwm.v"]["writable"] is True
    assert files["tb/pwm_tb.v"]["writable"] is False
    assert "design.yaml" in files


def test_query_design_graph_is_live(copy_design):
    """Phase 9 replaced the stub: the tool answers from the case's own netlist
    (more in tests/test_design_graph.py; retrieval tools: tests/test_memory.py)."""
    wd = copy_design("pwm")
    r = tools.query_design_graph(wd, "drivers", "cnt", depth=1)
    assert r.ok is True and r.summary.startswith("query_design_graph: drivers cnt")
    assert "en" in r.log_excerpt and "rst" in r.log_excerpt and "rtl/pwm.v:" in r.log_excerpt


# ---------------------------------------------------------------- sandbox

@pytest.mark.parametrize("bad", ["../counter/rtl/counter.v", "rtl/../../x", "/etc/passwd", ".git/config"])
def test_path_escape_rejected(copy_design, bad):
    wd = copy_design("counter")
    with pytest.raises(SandboxError):
        resolve_in_workdir(wd, bad)
    assert not tools.read_file(wd, bad).ok


def test_symlink_escape_rejected(copy_design, tmp_path):
    wd = copy_design("counter")
    (wd / "rtl" / "link").symlink_to(Path(wd).parent.parent)  # directory outside workdir
    with pytest.raises(SandboxError):
        resolve_in_workdir(wd, "rtl/link")
    secret = tmp_path / "secret.v"
    secret.write_text("SECRET_ANSWER_TEXT\n")
    (wd / "rtl" / "leak.v").symlink_to(secret)            # file outside workdir
    assert not tools.read_file(wd, "rtl/leak.v").ok
    grep = tools.grep_design(wd, "SECRET_ANSWER")
    assert grep.data["total"] == 0 and "SECRET" not in grep.log_excerpt
    listed = [f["path"] for f in tools.list_files(wd).data["files"]]
    assert "rtl/leak.v" not in listed and "rtl/counter.v" in listed


def test_tb_is_never_writable(copy_design):
    wd = copy_design("counter")
    assert check_writable(wd, "rtl/counter.v")
    for path in ("tb/counter_tb.v", "design.yaml", "tb/new.v", "../rtl/counter.v"):
        with pytest.raises(SandboxError):
            check_writable(wd, path)


# ---------------------------------------------------------------- excerpts and adapters

def test_excerpt_keeps_errors_and_caps_length():
    log = "\n".join([f"info {i}" for i in range(200)] + ["%Error: boom"] + [f"x{i}" for i in range(5)])
    ex = make_excerpt(log)
    assert "%Error: boom" in ex and "info 198" in ex and "info 100" not in ex
    many = "\n".join(f"%Warning: w{i}" for i in range(300))
    assert len(make_excerpt(many).splitlines()) <= tools.MAX_EXCERPT_LINES + 1


def test_direct_tools_match_tool_table(copy_design):
    wd = copy_design("counter")
    ts = direct_tools(wd)
    assert [t.name for t in ts] == list(tools.TOOLS)
    by_name = {t.name: t for t in ts}
    assert "workdir" not in by_name["read_file"].args
    out = parse_tool_output(by_name["read_file"].invoke({"path": "rtl/counter.v", "end_line": 2}))
    assert out["ok"] and out["tool"] == "read_file"
    assert json.loads(by_name["list_files"].invoke({}))["ok"]


def test_enabled_subset(copy_design):
    wd = copy_design("counter")
    names = [t.name for t in get_tools(wd, "direct", enabled=["run_sim", "read_file"])]
    assert names == ["run_sim", "read_file"]
    with pytest.raises(ValueError):
        get_tools(wd, "direct", enabled=["rm_rf"])
    with pytest.raises(ValueError):
        get_tools(wd, "telepathy")


def test_flow_dir_is_writable_and_searched(copy_design):
    wd = copy_design("stream_pipe")
    assert check_writable(wd, "flow/params.yaml")
    with pytest.raises(SandboxError):
        check_writable(wd, "design.yaml")
    hits = tools.grep_design(wd, "SP_LAST_OP").data["hits"]
    assert any(h.startswith("flow/params.yaml:") for h in hits)
