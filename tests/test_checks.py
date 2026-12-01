"""The checker must actually catch each kind of failure (otherwise bug cases look clean)."""
import pytest
from conftest import mutate

from flowmedic.checks import find_synth_problems, parse_test_lines, run_all_checks, run_sim

pytestmark = pytest.mark.docker


def test_lint_catches_undeclared_signal(container, copy_design):
    d = copy_design("counter")
    mutate(d / "rtl/counter.v", "count <= count + 1'b1;", "count <= cuont + 1'b1;")
    r = run_all_checks(d)
    assert not r.lint.ok
    assert "cuont" in r.lint.summary
    assert not r.ok


def test_sim_catches_logic_bug(container, copy_design):
    d = copy_design("counter")
    mutate(d / "rtl/counter.v", "if (at_bottom) count <= TOP;", "if (at_bottom) count <= {WIDTH{1'b1}};")
    r = run_all_checks(d)
    assert r.lint.ok and r.synth.ok
    assert not r.sim.ok
    assert "wrap_down" in r.failed_tests
    failed = next(t for t in r.sim.tests if t.name == "wrap_down")
    assert "count expected 9 got 15" in failed.message


def test_sim_single_test(container, copy_design):
    d = copy_design("fifo")
    mutate(d / "rtl/fifo.v", "assign full  = (count == DEPTH_V);", "assign full  = (count == DEPTH_V - 1'b1);")
    r = run_sim(d, test="full_flag")
    assert not r.ok
    assert [t.name for t in r.tests] == ["full_flag"]


def test_synth_catches_latch(container, copy_design):
    d = copy_design("traffic_fsm")
    mutate(d / "rtl/traffic_fsm.v", "        ns_light = RED;\n        ew_light = RED;\n", "")
    mutate(d / "rtl/traffic_fsm.v", "            default: begin ns_light = RED; ew_light = RED; end\n", "")
    r = run_all_checks(d)
    assert not r.synth.ok
    assert "inferred latch" in r.synth.summary


def test_synth_catches_multiple_drivers(container, copy_design):
    d = copy_design("pwm")
    mutate(d / "rtl/pwm.v", "    assign period_start = en && (cnt == {WIDTH{1'b0}});",
           "    assign period_start = en && (cnt == {WIDTH{1'b0}});\n    assign pwm_out = 1'b0;")
    r = run_all_checks(d)
    assert not r.synth.ok
    assert "multiple drivers" in r.synth.summary
    assert not r.ok


def test_compile_error_fails_sim(container, copy_design):
    d = copy_design("alu")
    mutate(d / "rtl/alu.v", "endmodule", "")
    r = run_sim(d)
    assert not r.ok
    assert r.summary.startswith("Compile failed")
    assert all(not t.passed for t in r.tests)


def test_parse_test_lines_marks_missing_tests_failed():
    out = "TEST a PASS\nTEST b FAIL: x expected 1 got 0 at cycle 3\n"
    res = {t.name: t for t in parse_test_lines(out, ["a", "b", "c"])}
    assert res["a"].passed
    assert not res["b"].passed and res["b"].message == "x expected 1 got 0 at cycle 3"
    assert not res["c"].passed


def test_find_synth_problems_ignores_no_latch_lines():
    assert find_synth_problems("No latch inferred for signal `\\alu.\\result'") == []
    assert find_synth_problems("Latch inferred for signal `\\x.\\y'") == ["inferred latch"]


def test_synth_catches_combinational_loop(container, copy_design):
    d = copy_design("alu")
    mutate(d / "rtl/alu.v", "OP_AND: result = a & b;", "OP_AND: result = a & b & {WIDTH{zero}};")
    r = run_all_checks(d)
    assert not r.synth.ok
    assert "combinational loop" in r.synth.summary


def test_lint_warning_fails_lint(container, copy_design):
    """A blocking assignment in a clocked block is only a warning (BLKSEQ), but -Wall fails it."""
    d = copy_design("fifo")
    mutate(d / "rtl/fifo.v", "rd_ptr  <= rd_ptr + 1'b1;", "rd_ptr  = rd_ptr + 1'b1;")
    r = run_all_checks(d)
    assert not r.lint.ok
    assert "BLKSEQ" in r.lint.summary
    assert not r.sim.ok   # the pointer now advances before rd_data samples it


def test_flow_config_problems_fail_lint(container, copy_design):
    d = copy_design("rv32_soc")
    mutate(d / "flow/params.yaml", "reset: resetn", "reset: rst")
    r = run_all_checks(d)
    assert not r.lint.ok and "flow config: reset 'rst' is not a port" in r.lint.summary


def test_flow_defines_and_params_reach_simulation(container, copy_design):
    d = copy_design("stream_pipe")
    assert run_sim(d).ok
    mutate(d / "flow/params.yaml", "  SP_LAST_OP: 5", "  SP_LAST_OP: 4")   # define used by the RTL
    assert not run_sim(d).ok
    mutate(d / "flow/params.yaml", "  SP_LAST_OP: 4", "  SP_LAST_OP: 5")
    mutate(d / "flow/params.yaml", "  FIFO_DEPTH: 4", "  FIFO_DEPTH: 3")   # parameter override via defparam
    assert not run_sim(d).ok


def test_flow_synth_script_is_used(container, copy_design):
    d = copy_design("stream_pipe")
    mutate(d / "flow/synth.ys", "rtl/sp_defs.v rtl/fifo.v", "rtl/fifo.v")   # defines file not read
    r = run_all_checks(d)
    assert r.lint.ok and r.sim.ok and not r.synth.ok
