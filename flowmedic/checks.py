"""Run the three design checks (lint, simulation, synthesis) and parse their results.

Every design folder has a `design.yaml` naming its RTL files, testbench files, top modules,
and test names. The tools run inside the Docker container (see `flowmedic/docker.py`).
Full logs are written under `runs/logs/` so the agent can read more than the summary.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from flowmedic import flow, noise
from flowmedic.config import ROOT, RUNS_DIR
from flowmedic.docker import run_in_container, to_container_path

LINT_TIMEOUT = 60
SIM_TIMEOUT = 120
SYNTH_TIMEOUT = 600   # the scale design (PicoRV32) synthesizes in ~15 s alone, slower under load
MAX_SUMMARY_LINES = 8

TEST_LINE = re.compile(r"^TEST (\S+) (PASS|FAIL)(?::\s*(.*))?$", re.MULTILINE)
# Yosys problems we treat as synthesis failures even if yosys exits 0.
SYNTH_PROBLEMS = [
    (re.compile(r"\$_?dlatch|\$_DLATCH", re.IGNORECASE), "inferred latch"),
    (re.compile(r"^Latch inferred for signal", re.MULTILINE), "inferred latch"),
    (re.compile(r"multiple (conflicting )?drivers|drivers conflicting", re.IGNORECASE), "multiple drivers"),
    (re.compile(r"(combinational|logic) loop", re.IGNORECASE), "combinational loop"),
]


@dataclass(frozen=True)
class DesignSpec:
    name: str
    top: str
    tb_top: str
    rtl: list[str]
    tb: list[str]
    tests: list[str]
    lint_waivers: tuple[str, ...] = ()   # Verilator warning classes waived for this design (third-party IP)
    # External designs (phase 12, CirFix) may not pass every check even when correct: only the
    # checks listed here are required; the others are reported as skipped by run_all_checks.
    checks: tuple[str, ...] = ("lint", "sim", "synth")
    include_dirs: tuple[str, ...] = ()   # `include search paths, relative to the design folder


@dataclass(frozen=True)
class TestResult:
    name: str
    passed: bool
    message: str = ""  # the FAIL detail, e.g. "count expected 9 got 15 at cycle 12"


@dataclass(frozen=True)
class CheckResult:
    tool: str            # "lint" | "sim" | "synth"
    ok: bool
    exit_code: int
    summary: str         # a few lines a human (or the agent) reads first
    log_path: str        # repo-relative path of the full log
    tests: list[TestResult] = field(default_factory=list)  # sim only


@dataclass(frozen=True)
class ChecksResult:
    design_dir: str
    lint: CheckResult
    sim: CheckResult
    synth: CheckResult

    @property
    def ok(self) -> bool:
        return self.lint.ok and self.sim.ok and self.synth.ok

    @property
    def failed_tests(self) -> list[str]:
        return [t.name for t in self.sim.tests if not t.passed]

    def summary(self) -> str:
        lines = []
        for r in (self.lint, self.sim, self.synth):
            lines.append(f"{r.tool}: {'PASS' if r.ok else 'FAIL'} - {r.summary.splitlines()[0] if r.summary else ''}")
        return "\n".join(lines)


def load_design(design_dir: str | Path) -> DesignSpec:
    path = _abs(design_dir) / "design.yaml"
    if not path.exists():
        raise FileNotFoundError(f"No design.yaml in {design_dir}")
    data = yaml.safe_load(path.read_text()) or {}
    missing = [k for k in ("name", "top", "tb_top", "rtl", "tb", "tests") if k not in data]
    if missing:
        raise ValueError(f"{path} is missing keys: {missing}")
    return DesignSpec(
        name=str(data["name"]), top=str(data["top"]), tb_top=str(data["tb_top"]),
        rtl=list(data["rtl"]), tb=list(data["tb"]), tests=list(data["tests"]),
        lint_waivers=tuple(str(w) for w in data.get("lint_waivers") or ()),
        checks=tuple(str(c) for c in data.get("checks") or ("lint", "sim", "synth")),
        include_dirs=tuple(str(d) for d in data.get("include_dirs") or ()),
    )


# ---------------------------------------------------------------- helpers

def _abs(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def _rel(path: str | Path) -> str:
    return _abs(path).resolve().relative_to(ROOT).as_posix()


def default_log_dir(design_dir: str | Path) -> Path:
    """runs/logs/<design path with / replaced by __>, e.g. runs/logs/designs__fifo."""
    return RUNS_DIR / "logs" / _rel(design_dir).replace("/", "__")


def _write_log(log_dir: Path, name: str, text: str) -> str:
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / name
    path.write_text(text)
    return _rel(path)


def _first_lines(text: str, pattern: str, limit: int = MAX_SUMMARY_LINES) -> list[str]:
    rx = re.compile(pattern)
    return [line.rstrip() for line in text.splitlines() if rx.search(line)][:limit]


# ---------------------------------------------------------------- lint

def lint_command(spec: DesignSpec, files: list[str] | None = None, design_dir: Path | None = None) -> list[str]:
    """Lint the whole design (files, top, defines, and params from the flow config), or a subset
    of its RTL files. A subset that does not contain the top module is linted without
    --top-module (and MULTITOP waived)."""
    cfg = flow.load_flow(design_dir, spec) if design_dir is not None else flow.FlowConfig(tuple(spec.rtl), spec.top)
    waivers = [f"-Wno-{w}" for w in spec.lint_waivers]
    chosen = files or list(cfg.files)
    top = ["--top-module", cfg.top, *flow.verilator_param_args(cfg)]
    if files and design_dir is not None:
        has_top = any(re.search(rf"\bmodule\s+{re.escape(spec.top)}\b", (design_dir / f).read_text()) for f in files)
        if not has_top:
            top = ["-Wno-MULTITOP"]
    incs = [f"-I{d}" for d in spec.include_dirs]
    return ["verilator", "--lint-only", "-Wall", *waivers, *incs, *flow.define_args(cfg), *chosen, *top]


def run_lint(design_dir: str | Path, log_dir: Path | None = None, files: list[str] | None = None) -> CheckResult:
    """Lint all RTL files, or just `files` (paths relative to the design folder). A whole-design
    lint also checks the flow config against the RTL and the testbench."""
    spec = load_design(design_dir)
    problems = [] if files else flow.sanity_problems(_abs(design_dir), flow.load_flow(_abs(design_dir), spec), spec)
    if problems:
        text = "\n".join(f"flow config: {p}" for p in problems)
        log_path = _write_log(log_dir or default_log_dir(design_dir), "lint.log", text + "\n")
        return CheckResult("lint", False, 1, text, log_path)
    r = run_in_container(lint_command(spec, files, _abs(design_dir)), cwd=_rel(design_dir), timeout=LINT_TIMEOUT)
    log = noise.add_noise(r.stdout + r.stderr, "lint", _abs(design_dir), spec.rtl)
    log_path = _write_log(log_dir or default_log_dir(design_dir), "lint.log", log)
    if r.ok:
        return CheckResult("lint", True, r.exit_code, "No lint warnings or errors.", log_path)
    issues = _first_lines(log, r"^%(Error|Warning)") or log.strip().splitlines()[:MAX_SUMMARY_LINES]
    return CheckResult("lint", False, r.exit_code, "\n".join(issues), log_path)


# ---------------------------------------------------------------- simulation

def parse_test_lines(output: str, expected: list[str]) -> list[TestResult]:
    """Turn TEST lines into results. Expected tests that never reported count as failed."""
    seen: dict[str, TestResult] = {}
    for name, status, message in TEST_LINE.findall(output):
        if name not in seen:  # keep the first report for a test
            seen[name] = TestResult(name, status == "PASS", (message or "").strip())
    results = [seen.get(n, TestResult(n, False, "test did not report (crash, timeout, or compile error)"))
               for n in expected]
    extra = [r for n, r in seen.items() if n not in expected]
    return results + extra


def compile_sim(design_dir: str | Path, tb_files: list[str], tb_top: str, vvp: str, log_dir: Path,
                timeout: int, extra_roots: tuple[str, ...] = ()):
    """iverilog with the flow config: filelist order, defines, and a defparam root for params.
    `extra_roots` adds more top-level modules (e.g. the probe's VCD dumper) from tb_files."""
    spec = load_design(design_dir)
    cfg = flow.load_flow(_abs(design_dir), spec)
    roots = ["-s", tb_top, *[a for r in extra_roots for a in ("-s", r)]]
    extra = []
    tb_text = "".join(_abs(design_dir).joinpath(f).read_text(errors="replace")
                      for f in spec.tb if _abs(design_dir).joinpath(f).is_file())
    inst = flow.dut_instance(tb_text) if tb_text else None
    src = flow.defparam_source(cfg, tb_top, inst[1] if inst else "dut")
    if src:
        log_dir.mkdir(parents=True, exist_ok=True)
        pfile = log_dir / f"flowmedic_params_{uuid.uuid4().hex[:8]}.v"
        pfile.write_text(src)
        roots += ["-s", "flowmedic_params"]
        extra = [to_container_path(_rel(pfile))]
    incs = [f"-I{d}" for d in spec.include_dirs]
    cmd = ["iverilog", "-g2012", *roots, *incs, *flow.define_args(cfg), "-o", vvp, *cfg.files, *tb_files, *extra]
    return run_in_container(cmd, cwd=_rel(design_dir), timeout=timeout)


def run_sim(design_dir: str | Path, test: str | None = None, log_dir: Path | None = None,
            timeout: int = SIM_TIMEOUT, plusargs: tuple[str, ...] = (), log_name: str | None = None) -> CheckResult:
    """Compile with Icarus and run the testbench (all tests, or one with `test`).
    `plusargs` are passed to vvp (e.g. +SEED=2 for seeded testbenches)."""
    spec = load_design(design_dir)
    cwd = _rel(design_dir)
    vvp = f"/tmp/flowmedic_{uuid.uuid4().hex}.vvp"
    log_dir = log_dir or default_log_dir(design_dir)
    log_name = log_name or (f"sim_{test}.log" if test else "sim.log")

    comp = compile_sim(design_dir, list(spec.tb), spec.tb_top, vvp, log_dir, timeout)
    if not comp.ok:
        log = comp.stdout + comp.stderr
        log_path = _write_log(log_dir, log_name, log)
        errors = _first_lines(log, r"error|syntax", MAX_SUMMARY_LINES) or log.strip().splitlines()[:MAX_SUMMARY_LINES]
        tests = parse_test_lines("", [test] if test else spec.tests)
        return CheckResult("sim", False, comp.exit_code, "Compile failed:\n" + "\n".join(errors), log_path, tests)

    args = ["vvp", "-n", vvp] + ([f"+TEST={test}"] if test else []) + list(plusargs)
    run = run_in_container(args, cwd=cwd, timeout=timeout)
    run_in_container(["rm", "-f", vvp], cwd=".")
    log = noise.add_noise(run.stdout + run.stderr, "sim", _abs(design_dir), spec.rtl)
    log_path = _write_log(log_dir, log_name, log)
    tests = parse_test_lines(run.stdout, [test] if test else spec.tests)
    failed = [t for t in tests if not t.passed]
    ok = run.ok and not failed and "ALL TESTS PASSED" in run.stdout
    if ok:
        summary = f"All {len(tests)} tests passed."
    else:
        detail = [f"TEST {t.name} FAIL: {t.message}" for t in failed][:MAX_SUMMARY_LINES]
        if not detail:
            detail = log.strip().splitlines()[-MAX_SUMMARY_LINES:]
        summary = f"{len(failed)} of {len(tests)} tests failed.\n" + "\n".join(detail)
    return CheckResult("sim", ok, run.exit_code, summary, log_path, tests)


SEED_PLUSARG = re.compile(r'\$value\$plusargs\s*\(\s*"(\w*SEED)=')


def seed_plusargs(design_dir: str | Path) -> list[str]:
    """Names of the seed plusargs the testbench reads (e.g. SEED, FLAKY_SEED); empty = deterministic."""
    spec = load_design(design_dir)
    text = "".join(_abs(design_dir).joinpath(f).read_text(errors="replace") for f in spec.tb
                   if _abs(design_dir).joinpath(f).is_file())
    return sorted(set(SEED_PLUSARG.findall(text)))


def run_external_sim(design_dir: str | Path, tb_files: list[str | Path], tb_top: str, tests: list[str],
                     log_dir: Path | None = None, log_name: str = "sim_external.log",
                     timeout: int = SIM_TIMEOUT) -> CheckResult:
    """Simulate the design's RTL against testbench files that live outside the design folder
    (repo-relative paths). Used by scoring for the hidden regression tests."""
    spec = load_design(design_dir)
    cwd = _rel(design_dir)
    tbs = [to_container_path(_rel(f)) for f in tb_files]
    vvp = f"/tmp/flowmedic_{uuid.uuid4().hex}.vvp"
    log_dir = log_dir or default_log_dir(design_dir)
    comp = compile_sim(design_dir, tbs, tb_top, vvp, log_dir, timeout)
    if not comp.ok:
        log_path = _write_log(log_dir, log_name, comp.stdout + comp.stderr)
        return CheckResult("sim", False, comp.exit_code, "Compile failed", log_path, parse_test_lines("", tests))
    run = run_in_container(["vvp", "-n", vvp], cwd=cwd, timeout=timeout)
    run_in_container(["rm", "-f", vvp], cwd=".")
    log_path = _write_log(log_dir, log_name, run.stdout + run.stderr)
    results = parse_test_lines(run.stdout, tests)
    failed = [t for t in results if not t.passed]
    ok = run.ok and not failed and "ALL TESTS PASSED" in run.stdout
    summary = f"All {len(results)} tests passed." if ok else f"{len(failed)} of {len(results)} tests failed."
    return CheckResult("sim", ok, run.exit_code, summary, log_path, results)


# ---------------------------------------------------------------- synthesis

def synth_script(spec: DesignSpec) -> str:
    """The `check -assert` before `synth` catches conflicting drivers that synth would optimize away."""
    reads = " ".join(spec.rtl)
    return (f"read_verilog -sv {reads}; hierarchy -check -top {spec.top}; proc; check -assert; "
            f"synth -top {spec.top}; check -assert; stat")


def find_synth_problems(log: str) -> list[str]:
    return sorted({label for rx, label in SYNTH_PROBLEMS if rx.search(log)})


def run_synth(design_dir: str | Path, log_dir: Path | None = None) -> CheckResult:
    """Run the design's flow/synth.ys if it has one, else the default script."""
    spec = load_design(design_dir)
    cfg = flow.load_flow(_abs(design_dir), spec)
    cmd = ["yosys", "-s", cfg.synth_script] if cfg.synth_script else ["yosys", "-p", synth_script(spec)]
    r = run_in_container(cmd, cwd=_rel(design_dir), timeout=SYNTH_TIMEOUT)
    raw = r.stdout + r.stderr
    problems = find_synth_problems(raw)          # judged on the real log, before any noise
    log = noise.add_noise(raw, "synth", _abs(design_dir), spec.rtl)
    log_path = _write_log(log_dir or default_log_dir(design_dir), "synth.log", log)
    if r.ok and not problems:
        return CheckResult("synth", True, r.exit_code, "Synthesis succeeded with no latches, multiple drivers, or loops.", log_path)
    lines = _first_lines(log, r"ERROR|Warning|Latch inferred|[Pp]roblem|driver|loop")
    head = f"Synthesis problems: {', '.join(problems)}" if problems else f"Yosys failed (exit {r.exit_code})"
    return CheckResult("synth", False, r.exit_code, "\n".join([head, *lines]), log_path)


# ---------------------------------------------------------------- all checks

def skipped(tool: str) -> CheckResult:
    return CheckResult(tool, True, 0, f"Skipped: {tool} is not required for this design "
                                      "(its reference version does not pass it cleanly).", "")


def run_all_checks(design_dir: str | Path, log_dir: Path | None = None,
                   sim_timeout: int = SIM_TIMEOUT) -> ChecksResult:
    """Run lint, sim, and synth on one design folder (checks the design does not require are
    reported as skipped; every designs/ and bench/ design requires all three)."""
    log_dir = log_dir or default_log_dir(design_dir)
    need = load_design(design_dir).checks
    return ChecksResult(
        design_dir=_rel(design_dir),
        lint=run_lint(design_dir, log_dir) if "lint" in need else skipped("lint"),
        sim=run_sim(design_dir, log_dir=log_dir, timeout=sim_timeout) if "sim" in need else skipped("sim"),
        synth=run_synth(design_dir, log_dir) if "synth" in need else skipped("synth"),
    )
