"""Design knowledge graph (phase 9): both backends must give the same answers.

The NetworkX backend always runs. Neo4j tests run when `make neo4j-up` has started the
database, and are skipped (not failed) otherwise.
"""
import pytest

from flowmedic import design_graph as dg
from flowmedic.tools import query_design_graph
from tests.conftest import mutate

BACKENDS = ["networkx", pytest.param("neo4j", marks=pytest.mark.skipif(
    not dg.neo4j_available(), reason="Neo4j is not running (make neo4j-up)"))]


@pytest.fixture(params=BACKENDS)
def backend(request, container):
    return request.param


def _names(rows, level=None):
    return {e.driver for lvl, e in rows if level is None or lvl == level}


def test_fifo_drivers_of_full(backend):
    g = dg.load_graph("designs/fifo", backend)
    assert g.backend == backend
    # full = (count == DEPTH): one hop back is count; two hops add count's own drivers
    assert _names(g.drivers_of("full", depth=1)) == {"fifo.count"}
    assert _names(g.drivers_of("full", depth=2), level=2) == {"fifo.count", "fifo.do_read", "fifo.do_write",
                                                              "fifo.rst"}
    # the edge says where the driving logic is written
    (_, edge), = g.drivers_of("full", depth=1)
    assert any(c.endswith("rtl/fifo.v:25") for c in edge.cells)


def test_fifo_fanout_users_describe(backend):
    g = dg.load_graph("designs/fifo", backend)
    assert {"fifo.full", "fifo.empty", "fifo.count"} <= {e.target for _, e in g.fanout_of("count", depth=1)}
    full = g.describe("full")
    assert (full.width, full.kind, full.module, full.src) == (1, "output", "fifo", "rtl/fifo.v:14")
    assert g.describe("count").kind == "output"
    assert g.describe("wr_ptr").kind == "reg"
    assert g.describe("mem").kind == "memory"
    assert {"fifo.wr_data", "fifo.wr_ptr"} <= _names(g.drivers_of("mem", depth=1))
    assert g.modules_using("do_write") == [("fifo", "fifo")]


def test_rv32_soc_hierarchy(backend):
    """Signals deep in the hierarchy, port aliases, and drivers that cross module ports."""
    g = dg.load_graph("designs/rv32_soc", backend)
    pc = g.describe("u_cpu.reg_pc")
    assert (pc.name, pc.width, pc.kind, pc.module) == ("rv32_soc.u_cpu.reg_pc", 32, "reg", "picorv32")
    assert pc.src.startswith("rtl/picorv32.v:")
    assert g.resolve("rv32_soc.u_cpu.reg_pc") == g.resolve("u_cpu.reg_pc") == pc.name
    # testbench paths, as probe_signals prints them, resolve too
    assert g.resolve("rv32_soc_tb.dut.u_cpu.reg_pc") == g.resolve("dut.u_cpu.reg_pc") == pc.name
    # generate-block names are optional in queries
    rd = g.describe("u_cpu.pcpi_mul.rd")
    assert rd.module == "picorv32_pcpi_mul" and rd.name.endswith("pcpi_mul.rd") and rd.kind == "reg"
    # a port connection: the SoC's mem_addr is the CPU's mem_addr and the RAM's/IO's addr
    assert {"rv32_soc.u_cpu.mem_addr", "rv32_soc.u_ram.addr"} <= set(g.describe("mem_addr").aliases)
    # drivers of the RAM's address input are the CPU's internal registers (plus the SoC reset input),
    # named inside the CPU and pointing at the CPU's source
    drivers = _names(g.drivers_of("u_ram.addr", depth=1)) - {"rv32_soc.resetn"}
    assert "rv32_soc.u_cpu.mem_addr" in drivers and all(d.startswith("rv32_soc.u_cpu.") for d in drivers)
    assert all(c.split("@")[1].startswith("rtl/picorv32.v:") for _, e in g.drivers_of("u_ram.addr", 1)
               for c in e.cells)
    # a submodule input with no logic in front of it is the same wire as the parent's net
    assert _names(g.drivers_of("u_cpu.clk", depth=1)) == {"rv32_soc.clk"}
    # fanout follows port aliases: readers filed under the SoC's name are found from either side
    cpu_reset_readers = {e.target for _, e in g.fanout_of("u_cpu.resetn", depth=1)}
    assert any(t.startswith("rv32_soc.u_cpu.") for t in cpu_reset_readers)
    assert cpu_reset_readers == {e.target for _, e in g.fanout_of("resetn", depth=1)}
    ram_addr_readers = {e.target for _, e in g.fanout_of("u_ram.addr", depth=1)}
    assert "rv32_soc.u_ram.mem" in ram_addr_readers or "rv32_soc.u_ram.rdata" in ram_addr_readers
    # pcpi_insn is used by the SoC top, the CPU, and both coprocessors
    modules = {t for _, t in g.modules_using("pcpi_insn")}
    assert {"picorv32", "picorv32_pcpi_mul", "picorv32_pcpi_div"} <= modules


def test_ambiguous_and_unknown_names(backend):
    g = dg.load_graph("designs/rv32_soc", backend)
    with pytest.raises(KeyError, match="ambiguous"):
        g.resolve("valid")              # u_ram.valid and u_io.valid
    with pytest.raises(KeyError, match="no signal"):
        g.resolve("no_such_signal")


def test_both_backends_agree(container):
    if not dg.neo4j_available():
        pytest.skip("Neo4j is not running (make neo4j-up)")
    for design, queries in [("designs/fifo", [("drivers", "full"), ("fanout", "count"), ("users", "count")]),
                            ("designs/rv32_soc", [("drivers", "u_cpu.reg_pc"), ("fanout", "mem_rdata"),
                                                  ("fanout", "u_ram.addr"), ("fanout", "u_cpu.resetn"),
                                                  ("users", "pcpi_insn"), ("describe", "mem_addr")])]:
        nx_g, neo_g = dg.load_graph(design, "networkx"), dg.load_graph(design, "neo4j")
        for kind, sig in queries:
            assert dg.query_text(nx_g, kind, sig) == dg.query_text(neo_g, kind, sig)


def test_tool_on_broken_rtl_never_uses_clean_design(copy_design, container):
    """A case whose RTL does not parse gets 'graph unavailable', not the clean design's graph."""
    work = copy_design("fifo")
    mutate(work / "rtl/fifo.v", "assign full  = (count == DEPTH_V);", "assign full  = (count == DEPTH_V)")
    res = query_design_graph(work, "drivers", "full")
    assert not res.ok
    assert res.summary.startswith("graph unavailable: design does not parse, use grep_design/read_file")


def test_tool_uses_the_case_rtl_and_rebuilds_after_edits(copy_design, container):
    work = copy_design("fifo")
    res = query_design_graph(work, "drivers", "full", depth=1)
    assert res.ok and "count" in res.log_excerpt and res.data["backend"] in ("networkx", "neo4j")
    # change what drives full: the graph must follow the edited RTL
    mutate(work / "rtl/fifo.v", "assign full  = (count == DEPTH_V);", "assign full  = wr_en;")
    res = query_design_graph(work, "drivers", "full", depth=1)
    assert res.ok and "wr_en" in res.log_excerpt and "count" not in res.log_excerpt


def test_tool_follows_flow_config(copy_design, container):
    """stream_pipe needs the define from flow/params.yaml and the filelist order to parse."""
    work = copy_design("stream_pipe")
    res = query_design_graph(work, "describe", "u_fifo.count")
    assert res.ok, res.summary
    assert "u_fifo.count" in res.log_excerpt


def test_tool_rejects_bad_arguments(copy_design, container):
    work = copy_design("fifo")
    assert not query_design_graph(work, "loads", "full").ok
    assert not query_design_graph(work, "drivers", " ").ok
    res = query_design_graph(work, "drivers", "nope")
    assert not res.ok and "no signal" in res.summary
