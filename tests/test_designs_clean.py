"""Every original design must pass lint, every simulation test, and synthesis.

Bugs are only injected into designs that pass this test, so a broken original would
poison the whole benchmark.
"""
import pytest

from flowmedic.checks import load_design, run_all_checks
from flowmedic.config import DESIGNS_DIR

DESIGNS = sorted(p.name for p in DESIGNS_DIR.iterdir() if (p / "design.yaml").exists())

pytestmark = pytest.mark.docker


def test_six_tier1_designs_exist():
    assert {"counter", "fifo", "uart_tx", "alu", "traffic_fsm", "pwm"} <= set(DESIGNS)


@pytest.mark.parametrize("name", DESIGNS)
def test_design_is_clean(container, name):
    design_dir = DESIGNS_DIR / name
    spec = load_design(design_dir)
    assert 4 <= len(spec.tests) <= 8, "each design needs 4 to 8 tests"

    result = run_all_checks(design_dir)
    assert result.lint.ok, result.lint.summary
    assert result.synth.ok, result.synth.summary
    assert result.sim.ok, result.sim.summary
    reported = {t.name for t in result.sim.tests}
    assert set(spec.tests) <= reported, f"tests missing from sim output: {set(spec.tests) - reported}"
    assert all(t.passed for t in result.sim.tests)


@pytest.mark.parametrize("name", DESIGNS)
def test_hidden_suite_passes_on_clean_design(container, name):
    """The hidden regression suite (source in flowmedic/hidden_tb/) must pass on the original design."""
    import re
    from pathlib import Path
    from flowmedic.checks import run_external_sim
    tb = Path(__file__).resolve().parent.parent / "flowmedic" / "hidden_tb" / f"{name}_hidden_tb.v"
    tests = re.findall(r'should_run\("(\w+)"\)', tb.read_text())
    assert len(tests) >= 2
    r = run_external_sim(DESIGNS_DIR / name, [tb], f"{name}_hidden_tb", tests)
    assert r.ok, r.summary
