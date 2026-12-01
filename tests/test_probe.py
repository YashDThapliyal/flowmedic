"""probe_signals / list_signals: signal-level visibility into a simulation."""
import pytest

from flowmedic import tools
from flowmedic.probe import ProbeError, parse_vcd, pick_columns, probe, vcd_units_per_ns

pytestmark = pytest.mark.docker


def test_list_signals_modules_and_instances(copy_design):
    wd = copy_design("stream_pipe")
    top = tools.TOOLS["list_signals"](wd)
    assert top.ok and "fifo (rtl/fifo.v)" in top.log_excerpt and "top: stream_pipe" in top.log_excerpt
    sp = tools.TOOLS["list_signals"](wd, "stream_pipe").log_excerpt
    assert "u_fifo: fifo" in sp and "u_seq: counter" in sp and "u_alu: alu" in sp
    assert "reg [7:0] key" in sp
    assert not tools.TOOLS["list_signals"](wd, "nope").ok


def test_probe_values_match_the_design(container, copy_design):
    wd = copy_design("stream_pipe")
    r = tools.TOOLS["probe_signals"](wd, ["key", "op_idx", "u_fifo.count"], 3, 40, 50)
    assert r.ok, r.summary
    rows = [line.split("|") for line in r.log_excerpt.splitlines()[1:] if line.strip()[:1].isdigit()]
    header = [h.strip() for h in r.log_excerpt.splitlines()[0].split("|")]
    assert header == ["cycle", "key", "op_idx", "u_fifo.count"]
    assert rows[0][1].strip() == "5a"                       # KEY_INIT after reset
    assert any(row[2].strip() == "1" for row in rows)       # the sequencer advances after a transaction
    again = tools.TOOLS["probe_signals"](wd, ["key"], 3, 40)  # served from the cached dump
    first = again.log_excerpt.splitlines()[1].split("|")
    assert again.ok and first[0].strip() == "3" and first[1].strip() == "5a"


@pytest.mark.parametrize("signals,start,end", [
    ([], 0, 10), (["a; $finish"], 0, 10), (["key"], 10, 5), (["key"], 0, 99999), (["a"] * 9, 0, 10)])
def test_probe_rejects_bad_requests(copy_design, signals, start, end):
    wd = copy_design("stream_pipe")
    with pytest.raises(ProbeError):
        probe(wd, signals, start, end)


def test_probe_unknown_signal_suggests_names(container, copy_design):
    wd = copy_design("stream_pipe")
    r = tools.TOOLS["probe_signals"](wd, ["kee"], 0, 20)
    assert not r.ok and "list_signals" in r.summary


def test_vcd_parsing_units_and_columns():
    vcd = """$timescale 1ps $end
$scope module tb $end
$var wire 1 ! out $end
$scope module dut $end
$var wire 1 ! out $end
$var reg 4 " cnt [3:0] $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
0!
b0011 "
#10000
1!
"""
    assert vcd_units_per_ns(vcd) == 1000
    ids, changes, names = parse_vcd(vcd, ["out", "cnt"])
    assert set(names) == {"tb.out", "tb.dut.out", "tb.dut.cnt"}
    assert pick_columns(ids, ["out", "cnt"]) == ["tb.dut.out", "tb.dut.cnt"]
    assert (10000, "!", "1") in changes and (0, '"', "0011") in changes


def test_probe_uses_the_flow_build(container, copy_design):
    """stream_pipe needs SP_LAST_OP=5 from flow/params.yaml: the sequencer must wrap after 5, not 9."""
    wd = copy_design("stream_pipe")
    r = tools.TOOLS["probe_signals"](wd, ["op_idx"], 0, 600, 200)
    assert r.ok, r.summary
    values = {line.split("|")[1].strip() for line in r.log_excerpt.splitlines()[1:] if "|" in line}
    assert "5" in values and not values & {"6", "7", "8", "9"}


def test_probe_matches_a_real_failure_cycle(container, copy_design):
    """At the cycle a scoreboard FAIL line reports, the probed output equals the 'got' value."""
    import re
    from conftest import mutate
    wd = copy_design("stream_pipe")
    mutate(wd / "rtl/alu.v", "OP_SHR: result = a >> b[SW-1:0];", "OP_SHR: result = a >> b[1:0];")
    sim = tools.TOOLS["run_sim"](wd)        # full run: the probe numbers cycles from the start of the whole testbench
    m = re.search(r"got ([0-9a-f]+)\) at cycle (\d+)", sim.log_excerpt)
    assert m, sim.log_excerpt
    got, cycle = m.group(1), int(m.group(2))
    r = tools.TOOLS["probe_signals"](wd, ["out_data"], max(0, cycle - 3), cycle, 50)
    rows = [line.split("|") for line in r.log_excerpt.splitlines()[1:] if "|" in line]
    assert any(int(v[1].strip(), 16) == int(got, 16) for v in rows), (got, r.log_excerpt)
