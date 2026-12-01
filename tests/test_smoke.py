"""Smoke test: Verilator, Icarus Verilog, and Yosys all run in the container."""
import pytest

from flowmedic.docker import run_in_container, to_container_path

FIXTURE = "tests/fixtures/and_gate"

pytestmark = pytest.mark.docker


def test_verilator_lint_passes(container):
    r = run_in_container(["verilator", "--lint-only", "-Wall", "and_gate.v"], cwd=FIXTURE)
    assert r.exit_code == 0, r.stderr


def test_icarus_sim_prints_pass(container):
    r = run_in_container(
        ["sh", "-c", "iverilog -g2012 -o /tmp/and_gate.vvp and_gate.v tb_and_gate.v && vvp -n /tmp/and_gate.vvp"],
        cwd=FIXTURE,
    )
    assert r.exit_code == 0, r.stdout + r.stderr
    assert "PASS" in r.stdout


def test_yosys_synth_succeeds(container):
    r = run_in_container(["yosys", "-p", "read_verilog and_gate.v; synth -top and_gate; stat"], cwd=FIXTURE)
    assert r.exit_code == 0, r.stdout + r.stderr
    assert "Number of cells" in r.stdout


def test_nonzero_exit_is_reported(container):
    r = run_in_container(["sh", "-c", "exit 3"])
    assert r.exit_code == 3


def test_timeout_returns_124(container):
    r = run_in_container(["sleep", "5"], timeout=1)
    assert r.exit_code == 124
    assert "Timed out" in r.stderr


def test_path_translation():
    assert to_container_path(".") == "/work"
    assert to_container_path("designs/fifo/rtl") == "/work/designs/fifo/rtl"
    with pytest.raises(ValueError):
        to_container_path("../etc")
    with pytest.raises(ValueError):
        to_container_path("/etc/passwd")
