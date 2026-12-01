"""Retrieval: docs search quality on fixed queries, past-fix memory, and leakage rules.

Embeddings are cached in data/flowmedic.db (restored from the tracked data/flowmedic.seed.db), so these tests make no API calls.
"""
import csv
import json
import shutil

import pytest

from flowmedic import memory, tools
from flowmedic.config import BENCH_DIR, RUNS_DIR

FIXED_QUERIES = [
    ("Latch inferred for signal next_state from process", {"yosys-latches.md", "verilog-latches.md"}),
    ("%Warning-BLKSEQ: Blocking assignment '=' in sequential logic process", {"verilator-blkseq.md"}),
    ("%Error: Can't find definition of variable: 'cuont'", {"verilator-undeclared.md"}),
    ("Warning: Drivers conflicting with a constant 1'0 driver", {"yosys-multiple-drivers.md"}),
    ("%Warning-WIDTHEXPAND: Operator EQ expects 8 bits", {"verilator-width.md"}),
    ("found logic loop in module", {"yosys-comb-loops.md"}),
    ("TEST full_flag FAIL: full expected 1 got 0", {"verilog-off-by-one.md", "testbench-format.md"}),
]


def manifest():
    with open(BENCH_DIR / "manifest.csv") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def docs_db():
    memory.build_docs()   # idempotent; embeddings come from the cache after the first build
    return memory.DB_FILE


@pytest.mark.parametrize("query,expected", FIXED_QUERIES)
def test_lookup_docs_finds_the_right_note(docs_db, query, expected):
    hits = memory.lookup_docs(query, k=3)
    assert len(hits) == 3
    assert hits[0]["source"] in expected, [h["source"] for h in hits]


def test_kb_has_15_to_25_notes_all_indexed(docs_db):
    notes = sorted(p.name for p in memory.KB_DIR.glob("*.md"))
    assert 15 <= len(notes) <= 25
    with memory.connect() as con:
        indexed = {r[0] for r in con.execute("SELECT DISTINCT source FROM docs")}
    assert indexed == set(notes)


def test_chunking_keeps_title():
    text = "# Title\n\n" + "\n\n".join("para " + "x" * 400 for _ in range(5))
    chunks = memory.chunk_markdown(text, max_chars=900)
    assert len(chunks) > 1 and all(c.startswith("# Title") for c in chunks)


def test_case_id_from_workdir():
    assert memory.case_id_from_workdir("runs/fifo_bug_006-20261124-025906-704c/work") == "fifo_bug_006"
    assert memory.case_id_from_workdir("runs/_pytest/counter_x/work") == "counter_x"


# ---------------------------------------------------------------- past fixes + leakage

def fake_run(case_id, signature="sim failed: TEST full_flag FAIL: full expected 1 got 0"):
    return {"case_id": case_id, "run_id": f"{case_id}-20260101-000000-abcd", "outcome": "fixed",
            "diff": "--- a/rtl/fifo.v\n+++ b/rtl/fifo.v\n@@ -1 +1 @@\n-a\n+b\n",
            "diagnosis": {"root_cause": "full compares against DEPTH-1", "category": "logic"},
            "initial_checks": {"lint": {"ok": True}, "synth": {"ok": True},
                               "sim": {"ok": False, "summary": signature}}}


def test_past_fixes_accept_only_dev_cases(tmp_path):
    db = tmp_path / "m.db"
    shutil.copyfile(memory.DB_FILE, db)   # reuse cached embeddings...
    with memory.connect(db) as con:       # ...but start from an empty past-fix table
        con.execute("DELETE FROM past_fixes")
    rows = manifest()
    dev = next(r["case_id"] for r in rows if r["split"] == "dev" and r["design"] == "fifo")
    test = next(r["case_id"] for r in rows if r["split"] == "test")
    assert memory.add_past_fix(fake_run(dev), db)
    with pytest.raises(ValueError, match="dev"):
        memory.add_past_fix(fake_run(test), db)
    hits = memory.search_past_fixes("TEST full_flag FAIL: full expected 1 got 0", db=db)
    assert hits and hits[0]["case_id"] == dev and "DEPTH-1" in hits[0]["root_cause"]
    # never returns the case being debugged
    assert memory.search_past_fixes("full expected 1", exclude_case=dev, db=db) == []


def test_no_test_split_case_in_past_fix_memory():
    """Leakage test on the real memory DB: nothing from the test split, ever."""
    test_ids = {r["case_id"] for r in manifest() if r["split"] == "test"}
    assert not (memory.memory_case_ids() & test_ids)
    assert memory.memory_case_ids() <= memory.dev_case_ids()


def test_build_memory_ignores_test_rows(tmp_path):
    rows = manifest()
    test_case = next(r for r in rows if r["split"] == "test")
    run_id = f"{test_case['case_id']}-20260101-000000-beef"
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(json.dumps(fake_run(test_case["case_id"])))
    results = tmp_path / "results.csv"
    with open(results, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["case_id", "split", "status", "fix_success", "condition", "model", "run_id"])
        w.writeheader()
        # a test row, and a row that lies about its split: both must be ignored
        w.writerow({"case_id": test_case["case_id"], "split": "test", "status": "done", "fix_success": "1",
                    "condition": "full", "model": "m", "run_id": run_id})
        w.writerow({"case_id": test_case["case_id"], "split": "dev", "status": "done", "fix_success": "1",
                    "condition": "full", "model": "m", "run_id": run_id})
    db = tmp_path / "m.db"
    try:
        assert memory.build_memory(results, db) == 0
        assert memory.memory_case_ids(db) == set()
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


# ---------------------------------------------------------------- tool wrappers

def test_lookup_docs_tool(docs_db, copy_design):
    wd = copy_design("fifo")
    r = tools.TOOLS["lookup_docs"](wd, "Latch inferred for signal")
    assert r.ok and "latch" in r.log_excerpt.lower()
    assert not tools.TOOLS["lookup_docs"](wd, "  ").ok


def test_search_past_fixes_tool_excludes_own_case():
    """Full chain: a run folder named like a real dev case never gets that case back."""
    own = sorted(memory.memory_case_ids())[0]
    with memory.connect() as con:
        signature = con.execute("SELECT error_signature FROM past_fixes WHERE case_id=?", (own,)).fetchone()[0]
    work = RUNS_DIR / f"{own}-20260101-000000-abcd" / "work"
    work.mkdir(parents=True, exist_ok=True)
    try:
        r = tools.TOOLS["search_past_fixes"](work, signature, 5)
        hit_ids = [h["case_id"] for h in r.data["hits"]]
        assert r.ok and len(hit_ids) == 5
        assert own not in hit_ids
        # without the exclusion the same query finds the case itself first
        assert memory.search_past_fixes(signature, k=1)[0]["case_id"] == own
    finally:
        shutil.rmtree(work.parent, ignore_errors=True)
