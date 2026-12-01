"""External validation (phase 12): convert the CirFix benchmark into FlowMedic cases.

CirFix (Ahmad, Huang, Weimer, ASPLOS 2022; MIT license) has 32 defect scenarios in 11 Verilog
projects. Each scenario is a buggy design file, the correct ("golden") file, a CirFix testbench
that writes the design's outputs to a text file, and an oracle: the expected output recorded with
Synopsys VCS.

    make cirfix      # = scripts/fetch_cirfix.sh (pinned commit) + python -m flowmedic.cirfix

For every scenario this writes, all gitignored and regenerated deterministically:
  bench/external/cirfix/<case_id>/          rtl/ (buggy file under the golden name + the other
                                            project files), tb/ (the CirFix testbench unchanged, its
                                            oracle, and our wrapper oracle_check.v), design.yaml, flow/
  bench/external/cirfix/manifest.csv        runnable cases (split "cirfix")
  bench/external/cirfix/excluded.csv        scenarios that cannot run in our toolchain, and why
  bench/_answers/external/cirfix/<id>.json  ground truth: buggy-to-golden diff, lines, category
  bench/_answers/hidden_tests/<design>/     hidden differential test (golden vs patched design)

Case IDs (ext_01..) and design names (ext_<project>) are anonymous, and nothing the model sees
names CirFix: the model is told its case ID, so `cirfix_tff_wadden_buggy1` would invite recall.

Plausible fix = passes the CirFix oracle (the visible test). Correct fix = plausible AND the hidden
differential test passes: the patched design and the golden design are simulated side by side on
random inputs (fixed seeds, reset first) and compared after every cycle. Like inject.py, this
module is injector-side code: the agent never sees it or its outputs under bench/_answers/.
"""
from __future__ import annotations

import csv
import difflib
import json
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import yaml

from flowmedic.checks import run_all_checks, run_external_sim, run_lint, run_sim, run_synth
from flowmedic.config import ANSWERS_DIR, BENCH_DIR, ROOT
from flowmedic.docker import run_in_container, to_container_path

COMMIT = "8219cd0405fbd024c406703fa1b969abefaba81a"
SRC = ROOT / "external" / "cirfix" / "src"
OUT = BENCH_DIR / "external" / "cirfix"
ANSWERS = ANSWERS_DIR / "external" / "cirfix"
HIDDEN = ANSWERS_DIR / "hidden_tests"
VALIDATION_TIMEOUT = 120          # CirFix's own VCS runs used 5-40 s timeouts
DIFF_SEEDS, DIFF_CYCLES = 8, 200  # hidden differential test: random input sequences
CITATION = ("Hammad Ahmad, Yu Huang, Westley Weimer. CirFix: Automatically Repairing Defects in "
            "Hardware Design Code. ASPLOS 2022. https://github.com/hammad-a/verilog_repair")


@dataclass(frozen=True)
class Project:
    key: str
    path: str          # under benchmarks/
    sim_cmd: str       # CirFix's VCS command file (gives the file list; the testbench is first)
    oracle: str


PROJECTS = {
    "decoder_3_to_8": Project("decoder_3_to_8", "decoder_3_to_8", "vcs_sim_command", "oracle.txt"),
    "first_counter_overflow": Project("first_counter_overflow", "first_counter_overflow", "vcs_sim_command", "oracle.txt"),
    "flip_flop": Project("flip_flop", "flip_flop", "vcs_sim_command", "oracle.txt"),
    "fsm_full": Project("fsm_full", "fsm_full", "vcs_sim_command", "oracle.txt"),
    "lshift_reg": Project("lshift_reg", "lshift_reg", "vcs_sim_command", "oracle.txt"),
    "mux_4_1": Project("mux_4_1", "mux_4_1", "vcs_sim_command", "oracle_new.txt"),
    "i2c": Project("i2c", "opencores/i2c", "vcs_sim_command", "oracle.txt"),
    "sha3_keccak": Project("sha3_keccak", "opencores/sha3/low_throughput_core", "vcs_sim_command_keccak", "oracle_keccak.txt"),
    "sha3_padder": Project("sha3_padder", "opencores/sha3/low_throughput_core", "vcs_sim_command_padder", "oracle_padder.txt"),
    "tate_pairing": Project("tate_pairing", "opencores/pairing", "vcs_sim_command", "oracle.txt"),
    "reed_solomon_decoder": Project("reed_solomon_decoder", "opencores/reed_solomon_decoder", "vcs_sim_command", "oracle.txt"),
    "sdram_controller": Project("sdram_controller", "sdram_controller", "vcs_sim_command", "oracle.txt"),
}

# (project, buggy file, golden file, CirFix category, fault description) - the 32 scenarios of the
# paper, as listed in the artifact's prototype/experiments_results.xlsx.
SCENARIOS = (
    ("decoder_3_to_8", "decoder_3_to_8_wadden_buggy1.v", "decoder_3_to_8.v", "Cat 1", "Two numeric errors"),
    ("decoder_3_to_8", "decoder_3_to_8_wadden_buggy2.v", "decoder_3_to_8.v", "Cat 2", "Incorrect assignment"),
    ("first_counter_overflow", "first_counter_overflow_wadden_buggy1.v", "first_counter_overflow.v", "Cat 1", "Incorrect sensitivity list"),
    ("first_counter_overflow", "first_counter_overflow_wadden_buggy2.v", "first_counter_overflow.v", "Cat 1", "Else-if instead of if"),
    ("first_counter_overflow", "first_counter_overflow_kgoliya_buggy1.v", "first_counter_overflow.v", "Cat 1", "Counter never reset"),
    ("flip_flop", "tff_wadden_buggy1.v", "tff.v", "Cat 1", "Negated if-condition"),
    ("flip_flop", "tff_wadden_buggy2.v", "tff.v", "Cat 1", "True and false branches of if-statement swapped"),
    ("fsm_full", "fsm_full_wadden_buggy1.v", "fsm_full.v", "Cat 1", "Default in case statement omitted"),
    ("fsm_full", "fsm_full_wadden_buggy2.v", "fsm_full.v", "Cat 2", "Assignment to next state omitted, default cases in case statement omitted"),
    ("fsm_full", "fsm_full_ssscrazy_buggy1.v", "fsm_full.v", "Cat 2", "Assignment to next state omitted, state omitted from sensitivity list"),
    ("fsm_full", "fsm_full_ssscrazy_buggy2.v", "fsm_full.v", "Cat 1", "Blocking instead of nonblocking assignments"),
    ("lshift_reg", "lshift_reg_wadden_buggy1.v", "lshift_reg.v", "Cat 1", "Blocking instead of nonblocking assignments"),
    ("lshift_reg", "lshift_reg_wadden_buggy2.v", "lshift_reg.v", "Cat 1", "Negated if-condition"),
    ("lshift_reg", "lshift_reg_kgoliya_buggy1.v", "lshift_reg.v", "Cat 1", "Incorrect sensitivity list"),
    ("mux_4_1", "mux_4_1_wadden_buggy1.v", "mux_4_1.v", "Cat 2", "Three numeric errors"),
    ("mux_4_1", "mux_4_1_wadden_buggy2.v", "mux_4_1.v", "Cat 1", "Hex instead of binary numbers"),
    ("mux_4_1", "mux_4_1_kgoliya_buggy1.v", "mux_4_1.v", "Cat 1", "1 bit instead of 4 bit output wire"),
    ("i2c", "i2c_slave_model_wadden_buggy1.v", "i2c_slave_model.v", "Cat 2", "Incorrect sensitivity list"),
    ("i2c", "i2c_slave_model_wadden_buggy2.v", "i2c_slave_model.v", "Cat 2", "Incorrect assignment"),
    ("i2c", "i2c_master_bit_ctrl_kgoliya_buggy1.v", "i2c_master_bit_ctrl.v", "Cat 2", "Removed cmd_ack"),
    ("sha3_keccak", "keccak_wadden_buggy1.v", "keccak.v", "Cat 1", "For-loop going too long"),
    ("sha3_keccak", "keccak_wadden_buggy2.v", "keccak.v", "Cat 2", "Incorrect assignment to out_ready"),
    ("sha3_padder", "padder_ssscrazy_buggy1.v", "padder.v", "Cat 2", "Not checking for buffer overflow during assignment"),
    ("sha3_keccak", "round_ssscrazy_buggy1.v", "round.v", "Cat 1", "Logical instead of bitwise negation"),
    ("tate_pairing", "tate_pairing_wadden_buggy1.v", "tate_pairing.v", "Cat 1", "Incorrect bitshifting"),
    ("tate_pairing", "tate_pairing_wadden_buggy2.v", "tate_pairing.v", "Cat 2", "Incorrect instantiation of module"),
    ("tate_pairing", "tate_pairing_kgoliya_buggy1.v", "tate_pairing.v", "Cat 1", "> instead of >> for bitshifting"),
    ("reed_solomon_decoder", "BM_lamda_ssscrazy_buggy1.v", "BM_lamda.v", "Cat 1", "Insufficient bits for numeric value"),
    ("reed_solomon_decoder", "out_stage_ssscrazy_buggy1.v", "out_stage.v", "Cat 2", "Removed posedge reset from sensitivity list (sync vs async reset)"),
    ("sdram_controller", "sdram_controller_wadden_buggy1.v", "sdram_controller.v", "Cat 2", "wr_data_r not reset correctly, rd_data_r assigned incorrectly"),
    ("sdram_controller", "sdram_controller_wadden_buggy2.v", "sdram_controller.v", "Cat 1", "Numeric error in parameter"),
    ("sdram_controller", "sdram_controller_kgoliya_buggy2.v", "sdram_controller.v", "Cat 2", "Default in case statement omitted"),
)
BUGGY_ALIASES: dict[str, str] = {}   # buggy file name in SCENARIOS -> file name in the artifact, if they differ

BUG_REPORT = """# Bug report

`make check` failed on design `{design}`: the testbench's recorded outputs do not match its
expected-output file (tb/{oracle}). Required checks for this design: {checks}.
"""


# ---------------------------------------------------------------- reading the artifact

def case_id(buggy: str) -> str:
    """Anonymous ID (ext_01..ext_32, in SCENARIOS order). The model sees the case ID in its prompt and
    log paths, so it must not name the benchmark or CirFix's buggy file (e.g. `..._wadden_buggy1`)."""
    index = next(i for i, sc in enumerate(SCENARIOS, start=1) if sc[1] == buggy)
    return f"ext_{index:02d}"


def project_files(project: Project) -> tuple[str, list[str]]:
    """(testbench file, design files in CirFix's compile order)."""
    cmd = (SRC / "benchmarks" / project.path / project.sim_cmd).read_text()
    files = re.search(r"-full64\s+(.*?)\s+-o\s+simv", cmd).group(1).split()
    return files[0], files[1:]


def headers(folder: Path, texts: list[str]) -> list[str]:
    """`include files the sources need (copied next to the RTL; the checks pass -I rtl)."""
    names = {n for t in texts for n in re.findall(r'`include\s+"([^"]+)"', t)}
    return sorted(n for n in names if (folder / n).is_file())


def modules_defined(text: str) -> list[str]:
    return re.findall(r"^\s*module\s+([A-Za-z_]\w*)", text, re.MULTILINE)


def instantiates(text: str, name: str) -> bool:
    return bool(re.search(rf"(?<![\w.$`]){re.escape(name)}\s*(#\s*\((?:[^()]|\([^()]*\))*\)\s*)?[A-Za-z_]\w*\s*\(",
                          _strip_comments(text)))


def _strip_comments(text: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.DOTALL)


def top_module(design_texts: dict[str, str], tb_text: str) -> str:
    defined = [m for t in design_texts.values() for m in modules_defined(t)]
    roots = [m for m in defined if not any(instantiates(t, m) for t in design_texts.values())]
    in_tb = [m for m in roots if instantiates(tb_text, m)] or [m for m in defined if instantiates(tb_text, m)]
    if not in_tb:
        raise ValueError("cannot find the module the testbench instantiates")
    return in_tb[0]


def tb_timescale(tb_text: str, folder: Path) -> str:
    m = re.search(r"`timescale\s+[^\n]+", tb_text)
    if m:
        return m.group(0).strip()
    for inc in re.findall(r'`include\s+"([^"]+)"', tb_text):
        p = folder / inc
        if p.is_file():
            m = re.search(r"`timescale\s+[^\n]+", p.read_text(errors="replace"))
            if m:
                return m.group(0).strip()
    return ""


def tb_module(tb_text: str) -> str:
    return modules_defined(tb_text)[0]


def tb_output_file(tb_text: str) -> str:
    return re.search(r'\$fopen\s*\(\s*"([^"]+)"', tb_text).group(1)


def oracle_end_time(oracle_text: str) -> int:
    last = [ln for ln in oracle_text.splitlines() if ln.strip()][-1]
    return int(float(last.split(",")[0]))


def port_names(text: str, top: str) -> list[str]:
    m = re.search(rf"\bmodule\s+{re.escape(top)}\b.*?\((.*?)\)\s*;", _strip_comments(text), re.DOTALL)
    return re.findall(r"([A-Za-z_]\w*)\s*(?:,|$)", m.group(1).strip()) if m else []


CLOCKS = ("clk", "clock", "CLK", "clk_i", "wb_clk_i")
RESETS = ("rst", "reset", "rst_n", "rstn", "resetn", "reset_n", "nreset", "rst_ni", "rst_i", "RST", "wb_rst_i", "rst_b")


# ---------------------------------------------------------------- generated testbench pieces

def wrapper_source(tb_mod: str, timescale: str, out_file: str, oracle: str, end_time: int) -> str:
    """Our checker (not CirFix code): runs the CirFix testbench unchanged, stops one time unit
    after the oracle's last sample, and compares the recorded outputs with the oracle line by
    line. Extra trailing output lines are ignored (CirFix's VCS runs were cut off by a timeout)."""
    return f"""{timescale}
// FlowMedic wrapper: runs the testbench and compares its recorded outputs with the expected-output file.
module oracle_check;
    {tb_mod} tb_inst ();

    integer fo, fr, n, bad, first_bad, ro, rr;
    reg [8*4096-1:0] lo, lr;

    initial begin
        #({end_time} + 1);
        $finish;
    end

    final begin
        $fflush;
        fo = $fopen("{out_file}", "r");
        fr = $fopen("tb/{oracle}", "r");
        n = 0; bad = 0; first_bad = 0;
        if (fo == 0) begin
            $display("TEST oracle FAIL: the testbench wrote no output file ({out_file})");
            $display("TESTS FAILED: 1");
        end else begin
            while (!$feof(fr)) begin
                lr = 0; lo = 0;
                rr = $fgets(lr, fr);
                if (rr != 0) begin
                    n = n + 1;
                    ro = $feof(fo) ? 0 : $fgets(lo, fo);
                    if (ro == 0 || lo != lr) begin
                        bad = bad + 1;
                        if (first_bad == 0) first_bad = n;
                    end
                end
            end
            if (bad == 0) begin
                $display("TEST oracle PASS");
                $display("ALL TESTS PASSED");
            end else begin
                $display("TEST oracle FAIL: %0d of %0d output lines differ from the oracle (first at line %0d)",
                         bad, n, first_bad);
                $display("TESTS FAILED: 1");
            end
        end
    end
endmodule
"""


def rename_modules(text: str, names: list[str], prefix: str = "golden_") -> str:
    """Rename module definitions and instantiations of `names` (golden copy for the hidden test)."""
    for name in names:
        text = re.sub(rf"\bmodule\s+{re.escape(name)}\b", f"module {prefix}{name}", text)
        text = re.sub(rf"(?<![\w.$`]){re.escape(name)}(\s*(?:#\s*\((?:[^()]|\([^()]*\))*\)\s*)?[A-Za-z_]\w*\s*\()",
                      rf"{prefix}{name}\1", text)
    return text


def diff_tb_source(top: str, ports: list[dict], timescale: str) -> str:
    """Hidden differential testbench: the design under test and the renamed golden design get
    the same random inputs (fixed seeds, reset first) and every output is compared with !==
    (4-state) after every cycle."""
    clk = next((p for p in ports if p["dir"] == "input" and p["name"] in CLOCKS), None)
    rst = next((p for p in ports if p["dir"] == "input" and p["name"] in RESETS), None)
    active_low = bool(rst) and (rst["name"].endswith("n") or rst["name"].endswith("_b") or rst["name"].startswith("n"))
    ins = [p for p in ports if p["dir"] == "input" and p not in (clk, rst)]
    outs = [p for p in ports if p["dir"] == "output"]
    ios = [p for p in ports if p["dir"] == "inout"]

    def vec(p):
        return f"[{p['width'] - 1}:0] " if p["width"] > 1 else ""

    lines = [timescale, "// Hidden differential test (generated by flowmedic/cirfix.py).", "module cirfix_diff_tb;"]
    for p in ports:
        if p["dir"] == "input":
            lines.append(f"    reg {vec(p)}{p['name']};")
        elif p["dir"] == "output":
            lines.append(f"    wire {vec(p)}dut_{p['name']}, ref_{p['name']};")
        else:
            lines.append(f"    wire {vec(p)}dut_{p['name']}, ref_{p['name']};   // inout, left undriven by the test")

    def conns(side):
        return ", ".join(f".{p['name']}({p['name'] if p['dir'] == 'input' else side + '_' + p['name']})" for p in ports)

    lines += [f"    {top} dut ({conns('dut')});", f"    golden_{top} golden ({conns('ref')});",   # (`ref` is a SystemVerilog keyword)
              "    integer seed, s, cyc, errors, first_seed, first_cyc;", "",
              "    task drive_random;", "    begin"]
    def rnd(p):   # $random gives 32 bits; concatenate enough of them for wide inputs
        k = (p["width"] + 31) // 32
        return "$random(seed)" if k == 1 else "{" + ", ".join(["$random(seed)"] * k) + "}"

    lines += [f"        {p['name']} = {rnd(p)};" for p in ins] or ["        ;"]
    lines += ["    end", "    endtask", "", "    task step;", "    begin"]
    lines += (["        #5 " + clk["name"] + " = 1;", "        #5 " + clk["name"] + " = 0;"] if clk else ["        #10;"])
    lines += ["    end", "    endtask", "", "    task compare;", "    begin"]
    for p in outs:
        lines.append(f"        if (dut_{p['name']} !== ref_{p['name']}) begin")
        lines.append("            errors = errors + 1;")
        lines.append("            if (first_cyc < 0) begin first_seed = s; first_cyc = cyc; end")
        lines.append("        end")
    lines += ["    end", "    endtask", "", "    initial begin", "        errors = 0; first_cyc = -1; first_seed = 0;",
              f"        for (s = 1; s <= {DIFF_SEEDS}; s = s + 1) begin", "            seed = s * 7919;"]
    if clk:
        lines.append(f"            {clk['name']} = 0;")
    if rst:
        lines += [f"            {rst['name']} = {0 if active_low else 1};", "            drive_random;",
                  "            repeat (4) step;", f"            {rst['name']} = {1 if active_low else 0};"]
    lines += [f"            for (cyc = 0; cyc < {DIFF_CYCLES}; cyc = cyc + 1) begin", "                drive_random;",
              "                step;", "                compare;", "            end", "        end",
              "        if (errors == 0) begin",
              '            $display("TEST differential PASS");', '            $display("ALL TESTS PASSED");',
              "        end else begin",
              '            $display("TEST differential FAIL: %0d output mismatches (first: seed %0d, cycle %0d)", '
              "errors, first_seed, first_cyc);",
              '            $display("TESTS FAILED: 1");', "        end", "        $finish;", "    end", "endmodule", ""]
    _ = ios
    return "\n".join(lines)


def yosys_ports(folder: Path, files: list[str], top: str) -> list[dict]:
    """Ports of the golden top module (name, direction, width), from Yosys."""
    out = folder / "_ports.json"
    out.unlink(missing_ok=True)
    script = (f"read_verilog -sv -I rtl {' '.join(files)}; hierarchy -top {top}; proc; "
              f"write_json {to_container_path(out.relative_to(ROOT))}")
    res = run_in_container(["yosys", "-q", "-p", script], cwd=folder.relative_to(ROOT).as_posix(), timeout=300)
    if not res.ok or not out.exists():
        raise RuntimeError(f"yosys could not read the golden design: {(res.stdout + res.stderr)[-300:]}")
    data = json.loads(out.read_text())
    out.unlink()
    mod = next(v for k, v in data["modules"].items() if k.split("\\")[-1] == top)
    order = port_names("\n".join((folder / f).read_text(errors="replace") for f in files), top)
    ports = [{"name": n, "dir": p["direction"], "width": len(p["bits"])} for n, p in mod["ports"].items()]
    return sorted(ports, key=lambda p: order.index(p["name"]) if p["name"] in order else 999)


# ---------------------------------------------------------------- ground truth

def answer_record(cid: str, design: str, file: str, buggy: str, golden: str, cat: str, desc: str) -> dict:
    """Changed lines (in the buggy file's numbering), ignoring whitespace-only differences."""
    b, g = buggy.splitlines(), golden.splitlines()
    nows = lambda t: re.sub(r"\s+", "", t)    # noqa: E731 - reformatting is not part of the bug
    sm = difflib.SequenceMatcher(None, [nows(x) for x in b], [nows(x) for x in g], autojunk=False)
    lines: list[int] = []
    for op, i1, i2, _, _ in sm.get_opcodes():
        if op == "equal":
            continue
        lines += list(range(i1 + 1, i2 + 1)) if i2 > i1 else [max(1, i1)]
    lines = sorted(set(lines))
    fix = "".join(difflib.unified_diff(buggy.splitlines(True), golden.splitlines(True), f"a/{file}", f"b/{file}"))
    return {"case_id": cid, "design": design, "category": "logic", "operator": f"cirfix_{cat.replace(' ', '').lower()}",
            "tier": "cirfix", "kind": cat, "file": file, "line": lines[0] if lines else 1,
            "locations": [{"file": file, "line": n} for n in lines], "description": desc,
            "original_snippet": "", "mutated_snippet": "", "fix_diff": fix, "failing_checks": ["sim"]}


# ---------------------------------------------------------------- conversion

def build_case(dest: Path, project: Project, buggy_name: str | None, golden_name: str) -> dict:
    """Write one case folder (buggy_name=None writes the golden design, used for validation)."""
    src = SRC / "benchmarks" / project.path
    tb_file, design_files = project_files(project)
    texts = {f: (src / f).read_text(errors="replace") for f in design_files}
    if buggy_name:
        texts[golden_name] = (src / buggy_name).read_text(errors="replace")
    tb_text = (src / tb_file).read_text(errors="replace")
    incs = headers(src, [*texts.values(), tb_text])
    top = top_module(texts, tb_text)
    shutil.rmtree(dest, ignore_errors=True)
    (dest / "rtl").mkdir(parents=True)
    (dest / "tb").mkdir()
    for f, t in texts.items():
        (dest / "rtl" / f).write_text(t)
    for inc in incs:
        shutil.copyfile(src / inc, dest / "rtl" / inc)
    shutil.copyfile(src / tb_file, dest / "tb" / tb_file)
    tb_list = [f"tb/{tb_file}", "tb/oracle_check.v"]
    if not re.search(r"`timescale", tb_text):
        # CirFix compiled the testbench first, so it ran with the default timescale; here the RTL
        # comes first, so reset compiler directives before the testbench to keep its time units.
        (dest / "tb" / "timescale_reset.v").write_text("// FlowMedic: keep the testbench's default timescale\n`resetall\n")
        tb_list.insert(0, "tb/timescale_reset.v")
    oracle_text = (src / project.oracle).read_text(errors="replace")
    shutil.copyfile(src / project.oracle, dest / "tb" / project.oracle)      # byte-identical
    (dest / "tb" / "oracle_check.v").write_text(wrapper_source(
        tb_module(tb_text), tb_timescale(tb_text, src), tb_output_file(tb_text), project.oracle,
        oracle_end_time(oracle_text)))
    rtl = [f"rtl/{f}" for f in design_files]
    ports = port_names("\n".join(texts.values()), top)
    spec = {"name": f"ext_{project.key}", "top": top, "tb_top": "oracle_check", "rtl": rtl,
            "tb": tb_list, "tests": ["oracle"], "checks": ["sim"],
            "include_dirs": ["rtl"]}
    (dest / "design.yaml").write_text(yaml.safe_dump(spec, sort_keys=False))
    flow = dest / "flow"
    flow.mkdir()
    (flow / "filelist.f").write_text("# RTL files in read order (CirFix's compile order)\n" + "\n".join(rtl) + "\n")
    (flow / "params.yaml").write_text("# Build configuration read by the checks (see flowmedic/flow.py)\n" + yaml.safe_dump(
        {"top": top, "clock": next((c for c in CLOCKS if c in ports), ""),
         "reset": next((r for r in RESETS if r in ports), ""), "params": {}, "defines": {}}, sort_keys=False))
    (flow / "synth.ys").write_text("# Yosys synthesis script for the synth check\n"
                                   f"read_verilog -sv -I rtl {' '.join(rtl)}\nhierarchy -check -top {top}\nproc\n"
                                   f"check -assert\nsynth -top {top}\ncheck -assert\nstat\n")
    write_bug_report(dest, ["sim"])
    return {"top": top, "rtl": rtl, "design": spec["name"]}


def write_bug_report(case_dir: Path, checks: list[str]) -> None:
    spec = yaml.safe_load((case_dir / "design.yaml").read_text())
    oracle = next(p.name for p in (case_dir / "tb").iterdir() if p.suffix == ".txt")
    (case_dir / "BUG_REPORT.md").write_text(BUG_REPORT.format(design=spec["name"], oracle=oracle,
                                                              checks=", ".join(checks)))


def clean_outputs(case_dir: Path) -> None:
    """Remove files the CirFix testbench wrote into the case folder during validation."""
    for p in case_dir.iterdir():
        if p.is_file() and p.name not in ("design.yaml", "BUG_REPORT.md"):
            p.unlink()


def hidden_result(case_dir: Path) -> bool:
    """Run the project's hidden differential test on a case folder (True = matches golden)."""
    from flowmedic.score import hidden_spec
    design = yaml.safe_load((case_dir / "design.yaml").read_text())["name"]
    files, top, tests = hidden_spec(design)
    return run_external_sim(case_dir, files, top, tests, log_name="hidden_validate.log",
                            timeout=VALIDATION_TIMEOUT).ok


def required_checks(golden_dir: Path) -> list[str]:
    """Sim is always required; lint and synth only if the golden design passes them cleanly."""
    need = ["sim"]
    if run_lint(golden_dir).ok:
        need.insert(0, "lint")
    if run_synth(golden_dir).ok:
        need.append("synth")
    return need


def write_hidden(project: Project, golden_dir: Path, info: dict, root: Path = HIDDEN) -> Path:
    """Golden design with renamed modules + the differential testbench (default: under bench/_answers/)."""
    folder = root / info["design"]
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    texts = {f: (golden_dir / f).read_text(errors="replace") for f in info["rtl"]}
    names = [m for t in texts.values() for m in modules_defined(t)]
    files = []
    for f, t in texts.items():
        name = "golden_" + Path(f).name
        (folder / name).write_text(rename_modules(t, names))
        files.append(name)
    src = SRC / "benchmarks" / project.path
    tb_file, _ = project_files(project)
    ports = yosys_ports(golden_dir, info["rtl"], info["top"])
    (folder / "cirfix_diff_tb.v").write_text(diff_tb_source(
        info["top"], ports, tb_timescale((src / tb_file).read_text(errors="replace"), src)))
    (folder / "hidden.yaml").write_text(yaml.safe_dump(
        {"tb": [*files, "cirfix_diff_tb.v"], "tb_top": "cirfix_diff_tb", "tests": ["differential"]}))
    return folder


def validate_project(project: Project, scratch: Path) -> tuple[dict | None, str, list[str]]:
    """Build the golden case; it must pass its oracle. Returns (info, reason, required checks)."""
    tb_file, _ = project_files(project)
    tb_text = (SRC / "benchmarks" / project.path / tb_file).read_text(errors="replace")
    absolute = re.findall(r'"(/(?:home|Users)/[^"]+)"', tb_text)
    if absolute:
        return None, (f"testbench reads its stimulus files from a hard-coded path on the CirFix author's machine "
                      f"({absolute[0]}); running it would mean changing the testbench"), []
    golden_dir = scratch / f"golden_{project.key}"
    info = build_case(golden_dir, project, None, "")
    res = run_sim(golden_dir, timeout=VALIDATION_TIMEOUT)
    if not res.ok:
        if res.exit_code == 124:
            return None, f"golden design does not finish within {VALIDATION_TIMEOUT} s under Icarus", []
        detail = (res.tests[0].message if res.tests and res.tests[0].message else res.summary.splitlines()[0])
        return None, f"golden design does not reproduce the VCS oracle under Icarus ({detail})", []
    return info, "", required_checks(golden_dir)


def convert(verbose: bool = True) -> tuple[list[dict], list[dict]]:
    if not (SRC / "benchmarks").is_dir():
        raise SystemExit("CirFix sources missing: run scripts/fetch_cirfix.sh (or make cirfix)")
    scratch = ROOT / "runs" / "_cirfix"
    shutil.rmtree(scratch, ignore_errors=True)
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.rmtree(ANSWERS, ignore_errors=True)
    for old in [*HIDDEN.glob("ext_*"), *HIDDEN.glob("cirfix_*")]:   # (cirfix_*: names before anonymizing)
        shutil.rmtree(old)
    OUT.mkdir(parents=True)
    ANSWERS.mkdir(parents=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        checked = dict(zip(PROJECTS, pool.map(lambda p: validate_project(p, scratch), PROJECTS.values())))
    rows, excluded = [], []
    for proj_key, buggy, golden, cat, desc in SCENARIOS:
        cid = case_id(buggy)
        project = PROJECTS[proj_key]
        info, reason, need = checked[proj_key]
        if info is None:
            excluded.append({"case_id": cid, "project": proj_key, "buggy_file": buggy, "reason": reason})
            continue
        if info["design"] not in {r["design"] for r in rows}:
            write_hidden(project, scratch / f"golden_{proj_key}", info)
        dest = OUT / cid
        src_name = BUGGY_ALIASES.get(buggy, buggy)
        build_case(dest, project, src_name, golden)
        spec = yaml.safe_load((dest / "design.yaml").read_text())
        spec["checks"] = need
        (dest / "design.yaml").write_text(yaml.safe_dump(spec, sort_keys=False))
        write_bug_report(dest, need)
        rows.append({"case_id": cid, "split": "cirfix", "design": info["design"], "category": "logic",
                     "tier": "cirfix", "project": proj_key, "buggy_file": buggy, "cirfix_category": cat,
                     "description": desc, "dest": dest, "golden": golden, "src_name": src_name})

    def check(row: dict) -> tuple[bool, str]:
        res = run_all_checks(row["dest"])
        clean_outputs(row["dest"])
        return (not res.ok), res.summary()

    with ThreadPoolExecutor(max_workers=4) as pool:
        verdicts = list(pool.map(check, rows))
    hidden_ok = {}
    for proj_key in {r["project"] for r in rows}:     # golden vs golden must pass the hidden test
        golden_dir = scratch / f"golden_{proj_key}"
        hidden_ok[proj_key] = hidden_result(golden_dir)
        clean_outputs(golden_dir)
    kept = []
    for row, (fails, summary) in zip(rows, verdicts):
        if not hidden_ok[row["project"]]:
            excluded.append({"case_id": row["case_id"], "project": row["project"], "buggy_file": row["buggy_file"],
                             "reason": "hidden differential test does not pass on the golden design itself"})
            shutil.rmtree(row["dest"])
            continue
        if not fails:
            excluded.append({"case_id": row["case_id"], "project": row["project"], "buggy_file": row["buggy_file"],
                             "reason": "buggy design passes the oracle under Icarus (the bug is not observable here)"})
            shutil.rmtree(row["dest"])
            continue
        src = SRC / "benchmarks" / PROJECTS[row["project"]].path
        answer = answer_record(row["case_id"], row["design"], f"rtl/{row['golden']}",
                               (src / row["src_name"]).read_text(errors="replace"),
                               (src / row["golden"]).read_text(errors="replace"), row["cirfix_category"],
                               row["description"])
        answer["hidden_detects_original_bug"] = not hidden_result(row["dest"])
        clean_outputs(row["dest"])
        (ANSWERS / f"{row['case_id']}.json").write_text(json.dumps(answer, indent=2, sort_keys=True) + "\n")
        kept.append(row)
        if verbose:
            print(f"{row['case_id']:45} ok   checks={yaml.safe_load((row['dest'] / 'design.yaml').read_text())['checks']}",
                  file=sys.stderr)
    fields = ["case_id", "split", "design", "category", "tier", "project", "buggy_file", "cirfix_category",
              "description"]     # buggy_file = CirFix's own name for the scenario (never shown to the model)
    with open(OUT / "manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(kept, key=lambda r: r["case_id"]))
    with open(OUT / "excluded.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["case_id", "project", "buggy_file", "reason"], lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(excluded, key=lambda r: r["case_id"]))
    (OUT / "SOURCE.md").write_text(f"Generated from CirFix commit {COMMIT} by flowmedic/cirfix.py.\n{CITATION}\n"
                                   "CirFix is MIT licensed (external/cirfix/LICENSE).\n")
    shutil.rmtree(scratch, ignore_errors=True)
    return kept, excluded


# ---------------------------------------------------------------- scoring extra (used by score.py)

def equivalence(workdir: Path, design: str, timeout: int = 120) -> str:
    """Optional evidence for a plausible fix: Yosys equivalence of the patched design against the
    golden design (equiv_make + equiv_simple + equiv_induct, 5-cycle sequential depth).
    Returns proven | not proven | timeout | n/a (Yosys could not set the check up)."""
    folder = HIDDEN / design
    spec_file = folder / "hidden.yaml"
    if not spec_file.exists() or not (workdir / "design.yaml").exists():
        return "n/a"
    golden = [to_container_path((folder / f).relative_to(ROOT)) for f in yaml.safe_load(spec_file.read_text())["tb"]
              if f.startswith("golden_")]
    spec = yaml.safe_load((workdir / "design.yaml").read_text())
    top = spec["top"]
    script = (f"read_verilog -sv -I rtl {' '.join(spec['rtl'])}; read_verilog -sv -I rtl {' '.join(golden)}; "
              f"proc; opt_clean; equiv_make golden_{top} {top} equiv; hierarchy -top equiv; "
              "equiv_simple -seq 5; equiv_induct -seq 5; equiv_status -assert")
    res = run_in_container(["yosys", "-q", "-p", script], cwd=workdir.relative_to(ROOT).as_posix(), timeout=timeout)
    log = res.stdout + res.stderr
    if res.ok:
        return "proven"
    if res.exit_code == 124:
        return "timeout"
    return "not proven" if "unproven" in log else "n/a"


def golden_verbatim(workdir: Path, answer: dict) -> bool | None:
    """Does the patched file equal CirFix's published golden file (ignoring whitespace)? A model
    that reproduces it exactly may have seen CirFix in training (the benchmark is public since 2022)."""
    proj = answer["design"].removeprefix("ext_")
    golden = SRC / "benchmarks" / PROJECTS[proj].path / Path(answer["file"]).name
    patched = workdir / answer["file"]
    if not golden.is_file():
        return None                         # CirFix sources not fetched: unknown, not "no"
    if not patched.is_file():
        return False
    norm = lambda t: re.sub(r"\s+", "", t)   # noqa: E731 - all whitespace ignored
    return norm(patched.read_text(errors="replace")) == norm(golden.read_text(errors="replace"))


def main() -> None:
    kept, excluded = convert()
    print(f"CirFix: {len(kept)} runnable cases, {len(excluded)} excluded (see {(OUT / 'excluded.csv').relative_to(ROOT)})")
    for e in excluded:
        print(f"  excluded {e['case_id']}: {e['reason']}")


if __name__ == "__main__":
    main()
