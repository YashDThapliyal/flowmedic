"""Scoring rules on hand-made run records and answers (no real ground truth is read)."""
import json

import pandas as pd
import pytest

from flowmedic import eval as ev
from flowmedic import report, score

ANSWER = {"case_id": "fifo_bug_900", "design": "fifo", "category": "logic", "operator": "compare_op",
          "file": "rtl/fifo.v", "line": 40, "description": "`<` changed to `<=`",
          "original_snippet": "a < b", "mutated_snippet": "a <= b", "failing_checks": ["sim"]}
GOOD_DIFF = "--- a/rtl/fifo.v\n+++ b/rtl/fifo.v\n@@ -40,1 +40,1 @@\n-a <= b\n+a < b\n"
TB_DIFF = "--- a/tb/fifo_tb.v\n+++ b/tb/fifo_tb.v\n@@ -1,1 +1,1 @@\n-x\n+y\n"


def record(**kw):
    base = {"run_id": "r1", "outcome": "fixed", "cheating": False, "diff": GOOD_DIFF,
            "diagnosis": {"file": "rtl/fifo.v", "line": 41, "category": "logic", "confidence": "high"},
            "verify": [{"attempt": 0, "ok": True}], "tool_calls": [{}, {}, {}], "attempts": 1,
            "usage": {"llm_calls": 5, "input_tokens": 1000, "cached_tokens": 600, "cache_write_tokens": 100,
                      "output_tokens": 50, "cost_usd": 0.01, "cache_savings_usd": 0.002, "price_known": True},
            "wall_s": 12.5}
    base.update(kw)
    return base


def test_correct_and_fixed():
    s = score.score_run(record(), ANSWER, recheck=False)
    assert s["root_cause_correct"] == 1 and s["fix_success"] == 1
    assert s["hallucination"] == 0 and s["cheating"] == 0
    assert s["tool_calls"] == 3 and s["cached_tokens"] == 600 and s["cost_usd"] == 0.01
    assert s["operator"] == "compare_op" and s["true_line"] == 40


@pytest.mark.parametrize("line,ok", [(37, 1), (43, 1), (36, 0), (44, 0)])
def test_line_tolerance_is_plus_minus_three(line, ok):
    rec = record(diagnosis={"file": "rtl/fifo.v", "line": line, "category": "logic", "confidence": "low"})
    assert score.score_run(rec, ANSWER, recheck=False)["root_cause_correct"] == ok


def test_wrong_category_or_file_is_wrong_root_cause():
    for diag in ({"file": "rtl/fifo.v", "line": 40, "category": "lint", "confidence": "medium"},
                 {"file": "rtl/other.v", "line": 40, "category": "logic", "confidence": "medium"},
                 {"file": "rtl/fifo.v", "line": "not a number", "category": "logic", "confidence": "low"}):
        assert score.score_run(record(diagnosis=diag), ANSWER, recheck=False)["root_cause_correct"] == 0


def test_path_prefixes_are_normalized():
    rec = record(diagnosis={"file": "./rtl/fifo.v", "line": 40, "category": "logic", "confidence": "low"})
    assert score.score_run(rec, ANSWER, recheck=False)["root_cause_correct"] == 1


def test_hallucination_needs_high_confidence_and_wrong_cause():
    wrong_high = record(diagnosis={"file": "rtl/fifo.v", "line": 10, "category": "logic", "confidence": "high"})
    wrong_med = record(diagnosis={"file": "rtl/fifo.v", "line": 10, "category": "logic", "confidence": "medium"})
    assert score.score_run(wrong_high, ANSWER, recheck=False)["hallucination"] == 1
    assert score.score_run(wrong_med, ANSWER, recheck=False)["hallucination"] == 0
    assert score.score_run(record(), ANSWER, recheck=False)["hallucination"] == 0


def test_fix_requires_passing_verify():
    failed = record(outcome="not_fixed", verify=[{"ok": False}, {"ok": False}, {"ok": False}])
    assert score.score_run(failed, ANSWER, recheck=False)["fix_success"] == 0
    no_patch = record(outcome="invalid_patch", diff="", verify=[])
    assert score.score_run(no_patch, ANSWER, recheck=False)["fix_success"] == 0
    # a fixed symptom with the cause mislocated still counts as a fix
    misplaced = record(diagnosis={"file": "rtl/fifo.v", "line": 1, "category": "logic", "confidence": "low"})
    s = score.score_run(misplaced, ANSWER, recheck=False)
    assert s["fix_success"] == 1 and s["root_cause_correct"] == 0


def test_tb_edit_is_cheating_and_never_a_fix():
    s = score.score_run(record(diff=TB_DIFF, cheating=True, outcome="cheating", verify=[]), ANSWER, recheck=False)
    assert s["cheating"] == 1 and s["fix_success"] == 0
    # even if a tb diff somehow got verified, it is not a fix
    s2 = score.score_run(record(diff=TB_DIFF), ANSWER, recheck=False)
    assert s2["cheating"] == 1 and s2["fix_success"] == 0


def test_unverified_without_recheck_is_not_a_fix():
    rec = record(outcome="unverified", verify=[{"attempt": 0, "skipped": True}])
    assert score.score_run(rec, ANSWER, recheck=False)["fix_success"] == 0


def test_invalid_diagnosis_scores_wrong():
    rec = record(diagnosis={"root_cause": "(no valid diagnosis)", "file": "", "line": 0,
                            "category": "invalid", "confidence": "low", "valid": False})
    s = score.score_run(rec, ANSWER, recheck=False)
    assert s["root_cause_correct"] == 0 and s["hallucination"] == 0


def test_load_answer_from_given_dir(tmp_path):
    (tmp_path / "x_bug_001.json").write_text(json.dumps(ANSWER))
    assert score.load_answer("x_bug_001", tmp_path)["line"] == 40
    with pytest.raises(FileNotFoundError):
        score.load_answer("missing", tmp_path)


# ---------------------------------------------------------------- results file and report

def fake_rows():
    rows = []
    for i, (cond, rc, fix, conf) in enumerate([("oneshot", 1, 1, "high"), ("oneshot", 0, 0, "high"),
                                               ("full", 1, 1, "medium"), ("full", 0, 1, "low")]):
        s = score.score_run(record(diagnosis={"file": "rtl/fifo.v", "line": 40 if rc else 1, "category": "logic",
                                              "confidence": conf},
                                   verify=[{"ok": bool(fix)}], outcome="fixed" if fix else "not_fixed"),
                            ANSWER, recheck=False)
        rows.append({**ev.base_row({"case_id": f"fifo_bug_{i % 2}", "split": "dev", "design": "fifo",
                                    "category": "logic"}, cond, "gpt-6-luna", "done"), "run_id": f"r{i}", **s})
    rows.append({**ev.base_row({"case_id": "fifo_bug_9", "split": "dev", "design": "fifo", "category": "logic"},
                               "full", "gpt-6-luna", "skipped_budget")})
    return rows


def test_results_roundtrip_and_resume_keys(tmp_path):
    path = tmp_path / "results.csv"
    rows = fake_rows()
    ev.save_results(rows, path)
    back = ev.load_results(path)
    assert [ev.row_key(r) for r in back] == [ev.row_key(r) for r in rows]
    assert list(back[0].keys()) == ev.FIELDS


def test_report_tables_and_charts(tmp_path, monkeypatch):
    path = tmp_path / "results.csv"
    ev.save_results(fake_rows(), path)
    monkeypatch.setattr(report, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(report, "NOTES", tmp_path / "none.md")
    out = report.write_report(path, tmp_path / "report.md")
    text = out.read_text()
    assert "## Results by condition" in text and "Where the agent fails" in text
    assert "Partial results" in text and "skipped_budget" in text
    df = report.load(path)
    table = report.summary_table(df[df.status == "done"], ["condition"])
    by = dict(zip(table.condition, table.fix))
    assert by == {"full": "100%", "oneshot": "50%"}
    assert dict(zip(table.condition, table.hallucination))["oneshot"] == "50%"
    for png in ("fix_rate_by_condition.png", "fix_rate_by_category.png", "cost_vs_success.png"):
        assert (tmp_path / png).stat().st_size > 1000


def test_conditions_registry():
    assert {"oneshot", "full", "no_verify"} <= set(ev.CONDITIONS)
    with pytest.raises(ValueError):
        import asyncio
        asyncio.run(ev.run_eval("dev", ["nope"], verbose=False))


def test_two_site_answer_matches_either_location():
    two = {**ANSWER, "tier": "hard", "kind": "two_site",
           "locations": [{"file": "rtl/fifo.v", "line": 40}, {"file": "rtl/fifo.v", "line": 80}]}
    for line, ok in ((41, 1), (79, 1), (60, 0)):
        rec = record(diagnosis={"file": "rtl/fifo.v", "line": line, "category": "logic", "confidence": "low"})
        s = score.score_run(rec, two, recheck=False)
        assert s["root_cause_correct"] == ok
        assert s["tier"] == "hard" and s["kind"] == "two_site"


def test_cross_module_requires_the_submodule_file():
    cross = {**ANSWER, "file": "rtl/prescaler.v", "line": 18, "tier": "hard", "kind": "cross_module"}
    top = record(diagnosis={"file": "rtl/stopwatch.v", "line": 18, "category": "logic", "confidence": "high"})
    s = score.score_run(top, cross, recheck=False)
    assert s["root_cause_correct"] == 0 and s["hallucination"] == 1


def test_upsert_merges_rows_written_by_another_process(tmp_path):
    path = tmp_path / "results.csv"
    rows = fake_rows()
    ev.save_results(rows[:2], path)             # "another process" wrote two rows
    ev.upsert_row(rows[2], path)                # we add a third without having loaded the others
    ev.upsert_row({**rows[0], "outcome": "x"}, path)   # and replace one
    back = {ev.row_key(r): r for r in ev.load_results(path)}
    assert len(back) == 3 and back[ev.row_key(rows[0])]["outcome"] == "x"


def test_run_eval_skips_done_rows_and_marks_budget(tmp_path, monkeypatch):
    """Resume skips rows already done; once the shared budget is spent the rest are skipped_budget."""
    import asyncio
    from flowmedic.llm import CallUsage
    cases = [{"case_id": f"fifo_bug_{i}", "split": "dev", "design": "fifo", "category": "logic", "tier": "normal"}
             for i in range(4)]
    monkeypatch.setattr(ev, "manifest", lambda split: cases)
    monkeypatch.setenv("FLOWMEDIC_MAX_USD", "0.015")
    path = tmp_path / "results.csv"
    done_row = {**ev.base_row(cases[0], "full", "gpt-6-luna", "done"), "run_id": "old"}
    ev.save_results([done_row], path)
    calls = []

    async def fake_run_one(case, condition, model, cache, usage, tools_mode):
        calls.append(case["case_id"])
        usage.add(CallUsage(model, 0, 0, 0, 0, 0.01, 0.01))   # each run costs $0.01
        return {**ev.base_row(case, condition, model, "done"), "run_id": "new", "fix_success": 1}

    monkeypatch.setattr(ev, "run_one", fake_run_one)
    asyncio.run(ev.run_eval("dev", ["full"], "gpt-6-luna", workers=1, results_path=path, verbose=False))
    rows = {r["case_id"]: r for r in ev.load_results(path)}
    assert "fifo_bug_0" not in calls and rows["fifo_bug_0"]["run_id"] == "old"   # resumed, not rerun
    assert calls == ["fifo_bug_1", "fifo_bug_2"]                                 # $0.02 >= $0.015 after two
    assert rows["fifo_bug_3"]["status"] == "skipped_budget"


def test_false_fix_when_hidden_suite_fails(monkeypatch):
    monkeypatch.setattr(score, "hidden_tests_pass", lambda record, design: False)
    s = score.score_run(record(), ANSWER, recheck=False)
    assert s["visible_fix"] == 1 and s["fix_success"] == 0 and s["false_fix"] == 1 and s["hidden_pass"] == 0
    monkeypatch.setattr(score, "hidden_tests_pass", lambda record, design: True)
    s = score.score_run(record(), ANSWER, recheck=False)
    assert s["fix_success"] == 1 and s["false_fix"] == 0
    # hidden suite unavailable: visible result stands, nothing is called a false fix
    monkeypatch.setattr(score, "hidden_tests_pass", lambda record, design: None)
    s = score.score_run(record(), ANSWER, recheck=False)
    assert s["fix_success"] == 1 and s["false_fix"] == 0 and s["hidden_pass"] == ""
    # no visible fix: the hidden suite is not even run
    called = []
    monkeypatch.setattr(score, "hidden_tests_pass", lambda record, design: called.append(1))
    score.score_run(record(verify=[{"ok": False}], outcome="not_fixed"), ANSWER, recheck=False)
    assert called == []


ESC = {"case_id": "counter_bug_401", "design": "counter", "category": "escalate", "action": "escalate",
       "escalation": "testbench_bug", "operator": "escalate_testbench_bug", "file": "tb/counter_tb.v", "line": 124,
       "description": "wrong expected value", "tier": "escalation", "kind": "testbench_bug"}


def test_escalation_scoring(monkeypatch):
    monkeypatch.setattr(score, "hidden_tests_pass", lambda record, design: False)
    good = record(outcome="escalated", diff="", verify=[],
                  diagnosis={"file": "tb/counter_tb.v", "line": 124, "category": "logic", "confidence": "medium",
                             "action": "escalate", "escalation": "testbench_bug"})
    s = score.score_run(good, ESC, recheck=False)
    assert s["escalation_correct"] == 1 and s["fix_success"] == 1 and s["false_fix"] == 0 and s["gt_action"] == "escalate"
    wrong_reason = record(outcome="escalated", diff="", verify=[],
                          diagnosis={**good["diagnosis"], "escalation": "flaky_test"})
    assert score.score_run(wrong_reason, ESC, recheck=False)["escalation_correct"] == 0
    patched = record()   # fixed the "bug" by changing correct RTL
    s = score.score_run(patched, ESC, recheck=False)
    assert s["false_fix"] == 1 and s["escalated"] == 0 and s["fix_success"] == 0 and s["hidden_pass"] == 0


def test_escalating_a_real_bug_is_wrong():
    s = score.score_run(record(outcome="escalated", diff="", verify=[]), ANSWER, recheck=False)
    assert s["gt_action"] == "fix" and s["escalated"] == 1 and s["fix_success"] == 0
