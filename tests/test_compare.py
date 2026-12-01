"""Phase 10 comparison math: Wilson intervals and the per-tier verdict wording."""
import pandas as pd
import pytest

from flowmedic import compare


@pytest.mark.parametrize("k,n,lo,hi", [(0, 10, 0.0, 0.278), (10, 10, 0.722, 1.0), (5, 10, 0.237, 0.763),
                                       (27, 30, 0.744, 0.965)])
def test_wilson_known_values(k, n, lo, hi):
    a, b = compare.wilson(k, n)
    assert a == pytest.approx(lo, abs=0.002) and b == pytest.approx(hi, abs=0.002)


def test_wilson_empty_and_rate_text():
    assert compare.wilson(0, 0) == (0.0, 0.0)
    assert compare.rate(pd.Series([1, 1, 0, 1])) == "75% [30-95] (n=4)"


def _rows(model, cond, fixes, cost):
    return [{"split": "test", "tier": "hard", "model": model, "condition": cond, "case_id": f"c{i}",
             "fix_success": f, "root_cause_correct": f, "false_fix": 0, "cost_usd": cost}
            for i, f in enumerate(fixes)]


def test_mcnemar_exact_known_values():
    assert compare.mcnemar_exact(0, 0) == 1.0
    assert compare.mcnemar_exact(0, 2) == pytest.approx(0.5)        # 2 coin flips both one way
    assert compare.mcnemar_exact(1, 3) == pytest.approx(0.625)
    assert compare.mcnemar_exact(0, 10) == pytest.approx(2 / 1024)


def test_verdict_is_honest_both_ways():
    """Paired test on the same cases: a real deficit is called out, a small one is 'no significant
    difference' with the nominal leader named, never 'matches'."""
    win = pd.DataFrame(_rows(compare.CHEAP, "full", [1] * 30, 0.004) + _rows(compare.BIG, "oneshot", [1] * 10 + [0] * 20, 0.03))
    assert "beats big one-shot" in compare.verdict(win, "hard") and "8x lower cost" in compare.verdict(win, "hard")
    lose = pd.DataFrame(_rows(compare.CHEAP, "full", [1] * 24 + [0] * 6, 0.004) + _rows(compare.BIG, "oneshot", [1] * 30, 0.03))
    assert "does NOT match" in compare.verdict(lose, "hard")          # 80% vs 100%: 0 vs 6 discordant, p=0.03
    close = pd.DataFrame(_rows(compare.CHEAP, "full", [1] * 27 + [0] * 3, 0.004) + _rows(compare.BIG, "oneshot", [1] * 29 + [0], 0.03))
    text = compare.verdict(close, "hard")
    assert "no significant difference" in text and "big one-shot nominally ahead" in text and "matches" not in text
    same = pd.DataFrame(_rows(compare.CHEAP, "full", [1] * 30, 0.004) + _rows(compare.BIG, "oneshot", [1] * 30, 0.03))
    assert "not proof of equality" in compare.verdict(same, "hard")
    assert "not enough runs" in compare.verdict(close, "scale")


def test_tier_table_and_section(tmp_path):
    rows = (_rows(compare.CHEAP, "full", [1, 1, 0, 1], 0.002) + _rows(compare.BIG, "oneshot", [1, 1, 1, 1], 0.02))
    df = pd.DataFrame(rows)
    table = compare.tier_table(df, "hard")
    assert list(table["condition"]) == ["big one-shot", "cheap agent"]
    assert table.loc[1, "fix (visible + hidden)"] == "75% [30-95] (n=4)"
    assert table.loc[0, "per 1,000 sessions"] == "$20.00" and table.loc[1, "cost / case"] == "$0.0020"
    esc = pd.DataFrame([{**r, "tier": "escalation"} for r in rows])
    assert "escalation accuracy" in compare.tier_table(esc, "escalation").columns
    lines = compare.section(df, tmp_path)
    assert lines[0].startswith("## Cheap model + harness") and (tmp_path / "cheap_vs_big_pareto.png").exists()
