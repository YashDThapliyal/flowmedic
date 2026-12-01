"""Noisy-log variants: benign lines are added to logs without changing any verdict."""
import json

import pytest

from flowmedic import noise, tools
from flowmedic.checks import run_all_checks
from flowmedic.config import BENCH_DIR, ROOT, RUNS_DIR

pytestmark = pytest.mark.docker


def noisy_case():
    table = json.loads((BENCH_DIR / "noise.json").read_text())
    case_id = sorted(table)[0]
    return next(BENCH_DIR.glob(f"*/{case_id}")), table[case_id]


def test_case_lookup_from_run_folder_names():
    assert noise.case_of(RUNS_DIR / "fifo_bug_301-20261124-010203-abcd" / "work") == "fifo_bug_301"
    assert noise.case_of(BENCH_DIR / "dev" / "fifo_bug_301") == "fifo_bug_301"


def test_noise_is_deterministic_and_mentions_real_files():
    case, seed = noisy_case()
    from flowmedic.checks import load_design
    rtl = load_design(case).rtl
    a = noise.noise_lines("lint", seed, case, rtl)
    assert a == noise.noise_lines("lint", seed, case, rtl) and len(a) == noise.LINES["lint"]
    assert all(any(f in line for f in rtl) or "MODULE" in line for line in a)
    assert noise.noise_locations(seed, case, rtl)


def test_noise_never_changes_verdicts(container):
    """The same case files, with and without noise: identical verdicts; only the logs differ."""
    import shutil
    case, _ = noisy_case()
    quiet_dir = RUNS_DIR / "_pytest" / "quiet_copy" / "work"        # not in noise.json -> no noise
    shutil.rmtree(quiet_dir.parent, ignore_errors=True)
    shutil.copytree(case, quiet_dir)
    try:
        noisy, quiet = run_all_checks(case), run_all_checks(quiet_dir)
        for name in ("lint", "sim", "synth"):
            assert getattr(noisy, name).ok == getattr(quiet, name).ok, name
        noisy_log = (ROOT / noisy.lint.log_path).read_text()
        quiet_log = (ROOT / quiet.lint.log_path).read_text()
        assert len(noisy_log.splitlines()) >= len(quiet_log.splitlines()) + noise.LINES["lint"]
        assert "waived" not in quiet_log
    finally:
        shutil.rmtree(quiet_dir.parent, ignore_errors=True)


def test_clean_cases_get_no_noise():
    table = json.loads((BENCH_DIR / "noise.json").read_text())
    other = next(p for p in sorted((BENCH_DIR / "test").iterdir()) if p.name not in table)
    assert noise.seed_for(other) is None
    assert noise.add_noise("line\n", "lint", other, ["rtl/x.v"]) == "line\n"
