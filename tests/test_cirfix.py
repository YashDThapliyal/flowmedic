"""Phase 12: the CirFix converter. Unit tests use small synthetic Verilog; the integration tests
run only when `make cirfix` has generated bench/external/cirfix/ (skipped cleanly otherwise).
Nothing here reads bench/_answers/."""
import csv

import pytest

from flowmedic import cirfix
from flowmedic.config import BENCH_DIR

COUNTER = """module cnt (input clk, input rst, output reg [3:0] q);
  always @(posedge clk) if (rst) q <= 0; else q <= q + 1;
endmodule
module top (input clk, input rst, output [3:0] q);
  cnt #(.W(4)) u_cnt (.clk(clk), .rst(rst), .q(q));
endmodule
"""


def test_scenario_table_matches_the_paper():
    assert len(cirfix.SCENARIOS) == 32
    ids = [cirfix.case_id(b) for _, b, *_ in cirfix.SCENARIOS]
    assert ids[0] == "ext_01" and len(set(ids)) == 32
    assert not any("cirfix" in i or "buggy" in i for i in ids)          # IDs reach the prompt: anonymous
    assert {p for p, *_ in cirfix.SCENARIOS} <= set(cirfix.PROJECTS)
    assert len({cirfix.PROJECTS[p].path for p, *_ in cirfix.SCENARIOS}) == 11       # 11 projects


def test_top_module_and_ports():
    assert cirfix.top_module({"a.v": COUNTER}, "top dut (.clk(c), .rst(r), .q(q));") == "top"
    assert cirfix.port_names(COUNTER, "top") == ["clk", "rst", "q"]
    assert cirfix.modules_defined(COUNTER) == ["cnt", "top"]


def test_rename_modules_renames_definitions_and_instances_only():
    out = cirfix.rename_modules(COUNTER, ["cnt", "top"])
    assert "module golden_cnt" in out and "module golden_top" in out
    assert "golden_cnt #(.W(4)) u_cnt" in out
    assert "q <= q + 1" in out and "u_golden" not in out      # signals and instance names untouched


def test_answer_lines_ignore_whitespace_only_changes():
    golden = "a\n  b <= 1;\ninput  x,\nd\n"
    buggy = "a\n    b <= 1;\ninput \t x,\nd2\n"              # lines 2-3 only reformatted, line 4 is the bug
    ans = cirfix.answer_record("cirfix_x", "cirfix_p", "rtl/x.v", buggy, golden, "Cat 1", "desc")
    assert [loc["line"] for loc in ans["locations"]] == [4]
    assert ans["category"] == "logic" and ans["tier"] == "cirfix" and "+d" in ans["fix_diff"]


def test_wrapper_stops_after_oracle_and_compares_lines():
    oracle = "time,q\n5,0\n15,1\n"
    src = cirfix.wrapper_source("my_tb", "`timescale 1ns/1ps", "out.txt", "oracle.txt", cirfix.oracle_end_time(oracle))
    assert "my_tb tb_inst ();" in src and "#(15 + 1);" in src and '"tb/oracle.txt"' in src
    assert "cirfix" not in src.lower()                                    # the model reads tb/: no benchmark name
    assert "TEST oracle PASS" in src and "ALL TESTS PASSED" in src and "TESTS FAILED: 1" in src


def test_differential_tb_drives_both_designs_and_resets_first():
    ports = [{"name": "clk", "dir": "input", "width": 1}, {"name": "rstn", "dir": "input", "width": 1},
             {"name": "d", "dir": "input", "width": 40}, {"name": "q", "dir": "output", "width": 4}]
    src = cirfix.diff_tb_source("top", ports, "")
    assert "top dut (" in src and "golden_top golden (" in src and " ref " not in src
    assert "rstn = 0;" in src and "rstn = 1;" in src                       # active-low reset first
    assert "d = {$random(seed), $random(seed)};" in src                    # 40-bit input fully random
    assert "dut_q !== ref_q" in src and "TEST differential" in src


GENERATED = BENCH_DIR / "external" / "cirfix" / "manifest.csv"
needs_cirfix = pytest.mark.skipif(not GENERATED.exists(), reason="CirFix cases not generated (make cirfix)")


@needs_cirfix
def test_generated_cases_are_clean_and_hide_the_golden_file():
    rows = list(csv.DictReader(GENERATED.open()))
    excluded = list(csv.DictReader((GENERATED.parent / "excluded.csv").open()))
    assert len(rows) + len(excluded) == 32 and all(e["reason"] for e in excluded)
    for r in rows:
        case = GENERATED.parent / r["case_id"]
        assert {p.name for p in case.iterdir()} <= {"rtl", "tb", "flow", "design.yaml", "BUG_REPORT.md"}
        project = cirfix.PROJECTS[r["project"]]
        golden_name = next(g for _, b, g, *_ in cirfix.SCENARIOS if b == r["buggy_file"])
        golden = (cirfix.SRC / "benchmarks" / project.path / golden_name).read_text(errors="replace")
        assert (case / "rtl" / golden_name).read_text(errors="replace") != golden       # the bug is in place
        assert all(p.read_text(errors="replace") != golden for p in case.rglob("*.v"))  # golden never shipped


@needs_cirfix
def test_every_case_has_ground_truth_and_a_hidden_test():
    """Existence only: tests never read bench/_answers/ (only scoring code does)."""
    from flowmedic.config import ANSWERS_DIR
    for r in csv.DictReader(GENERATED.open()):
        assert (ANSWERS_DIR / "external" / "cirfix" / f"{r['case_id']}.json").is_file()
        assert (ANSWERS_DIR / "hidden_tests" / r["design"] / "hidden.yaml").is_file()


def test_design_yaml_defaults_and_skipped_checks(tmp_path):
    """Designs without `checks` require all three; a check left out is reported as skipped."""
    from flowmedic import checks
    (tmp_path / "design.yaml").write_text("name: d\ntop: t\ntb_top: tb\nrtl: [rtl/a.v]\ntb: [tb/b.v]\ntests: [x]\n")
    spec = checks.load_design(tmp_path)
    assert spec.checks == ("lint", "sim", "synth") and spec.include_dirs == ()
    skipped = checks.skipped("lint")
    assert skipped.ok and skipped.summary.startswith("Skipped: lint is not required")


def test_external_answers_lookup(tmp_path):
    from flowmedic.score import load_answer
    (tmp_path / "external" / "cirfix").mkdir(parents=True)
    (tmp_path / "external" / "cirfix" / "ext_07.json").write_text('{"case_id": "ext_07", "tier": "cirfix"}')
    assert load_answer("ext_07", answers_dir=tmp_path)["tier"] == "cirfix"


def test_golden_verbatim_ignores_whitespace(tmp_path, monkeypatch):
    src = tmp_path / "src"
    proj = src / "benchmarks" / cirfix.PROJECTS["flip_flop"].path
    proj.mkdir(parents=True)
    (proj / "tff.v").write_text("module tff(input clk);\n  always @(posedge clk) q <= ~q;\nendmodule\n")
    work = tmp_path / "work" / "rtl"
    work.mkdir(parents=True)
    answer = {"design": "ext_flip_flop", "file": "rtl/tff.v"}
    monkeypatch.setattr(cirfix, "SRC", src)
    (work / "tff.v").write_text("module tff (input clk);\n\talways @(posedge clk)  q <= ~q;\nendmodule")
    assert cirfix.golden_verbatim(tmp_path / "work", answer) is True
    (work / "tff.v").write_text("module tff(input clk);\n  always @(negedge clk) q <= ~q;\nendmodule\n")
    assert cirfix.golden_verbatim(tmp_path / "work", answer) is False
    monkeypatch.setattr(cirfix, "SRC", tmp_path / "missing")
    assert cirfix.golden_verbatim(tmp_path / "work", answer) is None      # sources not fetched: unknown


def test_cirfix_report_section():
    import pandas as pd
    from flowmedic import compare
    rows = [{"split": "cirfix", "case_id": f"ext_{i:02d}", "model": compare.BIG, "condition": c, "visible_fix": v,
             "fix_success": f, "false_fix": int(v and not f), "root_cause_correct": 1, "cost_usd": 0.01,
             "equiv": "proven" if f else "", "golden_verbatim": 0, "hidden_detects_bug": 1}
            for i, (c, v, f) in enumerate([("oneshot", 1, 1), ("oneshot", 1, 0), ("full", 1, 1), ("full", 1, 1)])]
    text = "\n".join(compare.cirfix_section(pd.DataFrame(rows)))
    assert "External validation: CirFix" in text and "50% [9-91] (n=2)" in text and "21/32 plausible" in text


@needs_cirfix
def test_testbench_and_oracle_are_byte_identical_to_cirfix():
    """'Their testbench and oracle are used unchanged' as a checked claim."""
    for r in csv.DictReader(GENERATED.open()):
        project = cirfix.PROJECTS[r["project"]]
        tb_file, _ = cirfix.project_files(project)
        case = GENERATED.parent / r["case_id"]
        src = cirfix.SRC / "benchmarks" / project.path
        assert (case / "tb" / tb_file).read_bytes() == (src / tb_file).read_bytes()
        assert (case / "tb" / project.oracle).read_bytes() == (src / project.oracle).read_bytes()
        assert "cirfix" not in (case / "BUG_REPORT.md").read_text().lower()
        assert "cirfix" not in (case / "design.yaml").read_text().lower()
