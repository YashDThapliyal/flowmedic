"""Triage (13B): every action is an audit entry, and the triage state is folded from them."""
import pytest

from flowmedic.server import store


@pytest.fixture()
def db(tmp_path):
    return tmp_path / "triage.db"


def test_actions_fold_into_state_and_land_in_the_audit_log(db):
    store.triage("assign", ["fifo_bug_001", "fifo_bug_002"], "dana", actor="sam", db=db)
    store.triage("comment", ["fifo_bug_001"], "looks like the same pointer bug", actor="sam", db=db)
    store.triage("duplicate", ["fifo_bug_002"], "fifo_bug_001", actor="sam", db=db)
    store.triage("waive", ["fifo_bug_003"], "known flaky seed, tracked elsewhere", actor="sam", db=db)
    st = store.triage_state(db=db)
    assert st["fifo_bug_001"]["owner"] == "dana" and st["fifo_bug_001"]["assigned_by"] == "sam"
    assert st["fifo_bug_001"]["comments"][0]["text"] == "looks like the same pointer bug"
    assert st["fifo_bug_002"]["duplicate_of"] == "fifo_bug_001"
    assert st["fifo_bug_003"]["waived"] == "known flaky seed, tracked elsewhere"
    actions = [e["action"] for e in store.entries(db=db)]
    assert actions.count("assign") == 2 and {"comment", "duplicate", "waive"} <= set(actions)


def test_later_actions_override_and_unwaive_clears(db):
    store.triage("assign", ["a_bug_1"], "dana", db=db)
    store.triage("assign", ["a_bug_1"], "lee", db=db)
    store.triage("waive", ["a_bug_1"], "noise", db=db)
    store.triage("unwaive", ["a_bug_1"], "", db=db)
    st = store.triage_state(db=db)["a_bug_1"]
    assert st["owner"] == "lee" and st["waived"] is None


@pytest.mark.parametrize("action,cases,value", [
    ("delete", ["a_bug_1"], "x"),                    # unknown action
    ("assign", ["a_bug_1"], ""),                     # empty value
    ("duplicate", ["a_bug_1"], "a_bug_1"),           # duplicate of itself
    ("comment", [], "hi"),                           # no cases
    ("assign", ["../etc"], "dana"),                  # not a case id
    ("comment", ["a_bug_1"], "x" * 2001),            # too long
])
def test_invalid_actions_are_rejected(db, action, cases, value):
    with pytest.raises(ValueError):
        store.triage(action, cases, value, db=db)


def test_queue_applies_owner_waiver_and_rebin():
    from flowmedic.server.data import apply_triage
    rows = [{"case_id": "a_bug_1", "signature": "sim: x", "first_seen": 1, "last_run": 1, "owner": ""},
            {"case_id": "a_bug_2", "signature": "sim: x", "first_seen": 2, "last_run": 2, "owner": ""}]
    state = {"a_bug_1": {"owner": "dana", "waived": None, "duplicate_of": None, "comments": [], "bin": None},
             "a_bug_2": {"owner": "", "waived": "noise", "duplicate_of": None, "comments": [], "bin": "split: y"}}
    out = {r["case_id"]: r for r in apply_triage(rows, state)}
    assert out["a_bug_1"]["owner"] == "dana"
    assert out["a_bug_2"]["waived"] == "noise" and out["a_bug_2"]["bin"] == "split: y"
