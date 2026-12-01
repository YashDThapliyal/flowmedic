"""Review UI backend (phase 13): read endpoints work on real run records, and the API never
reads or serves anything under bench/_answers/ (several ways of trying)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from flowmedic.config import ANSWERS_DIR, RUNS_DIR
from flowmedic.server import data
from flowmedic.server.app import create_app

# runs/ is gitignored, so a fresh clone has no recorded runs: unpack the tracked bundle first
# (scripts/ui_runs.sh skips runs that already exist).
subprocess.run([str(Path(__file__).resolve().parents[1] / "scripts" / "ui_runs.sh"), "unpack"], check=True, capture_output=True)

client = TestClient(create_app())
ANSWER_KEYS = ("true_file", "true_line", "true_locations", "true_category", "true_description", "fix_diff",
               "original_snippet", "mutated_snippet", "operator")


def a_run_id():
    """A recorded (benchmark) run. Never a live run: the shared runs folder can hold real live runs
    waiting at review, which this test app restores on startup, and tests must not decide them."""
    rows = [r for r in client.get("/api/queue").json()["rows"] if r.get("condition") != "live" and not r.get("live_state")]
    assert rows, "no recorded runs to serve"
    return rows[0]["run_id"]


def test_queue_and_run_view():
    rows = client.get("/api/queue").json()["rows"]
    assert all(r["tag"] in ("NEW", "KNOWN", "REGRESSED", "WAIVED") for r in rows)
    assert all(r["case_id"] in data.cases() for r in rows)
    view = client.get(f"/api/runs/{a_run_id()}").json()
    assert view["events"] and view["gate"]["items"] and view["gate"]["not_verified"]
    assert view["gate"]["can_approve"] is False                    # recorded runs can never be approved


def test_no_answer_columns_anywhere():
    payloads = [client.get("/api/queue").text, client.get(f"/api/runs/{a_run_id()}").text,
                client.get("/api/results").text]
    for text in payloads:
        for key in ANSWER_KEYS:
            assert f'"{key}"' not in text, key


@pytest.mark.parametrize("url", [
    "/api/runs/..%2F..%2Fbench%2F_answers/file?path=rtl/a.v",
    "/api/runs/_answers/file?path=rtl/a.v",
    "/api/runs/{run}/file?path=../../../bench/_answers/hidden_tests/fifo/hidden.yaml",
    "/api/runs/{run}/file?path=/etc/passwd",
    "/api/runs/{run}/log/..%2F..%2F..%2Fbench%2F_answers%2Ffifo_bug_001.json",
    "/_answers/fifo_bug_001.json",
    "/..%2Fbench%2F_answers%2Fanswers.json",
])
def test_answers_are_never_served(url):
    r = client.get(url.format(run=a_run_id()))
    assert r.status_code in (403, 404, 503) or "case_id" not in r.text
    assert "root_cause" not in r.text and "fix_diff" not in r.text


def test_safe_path_refuses_answers_directly():
    with pytest.raises(data.Forbidden):
        data.safe_path(ANSWERS_DIR / "x.json", [ANSWERS_DIR.parent])
    with pytest.raises(data.Forbidden):
        data.safe_path(RUNS_DIR / ".." / "bench" / "_answers", [RUNS_DIR.parent])
    with pytest.raises(data.Forbidden):
        data.run_dir("../bench/_answers")


def test_files_and_logs_come_from_the_run_only():
    run = a_run_id()
    view = client.get(f"/api/runs/{run}").json()
    rtl = (view["record"].get("diagnosis") or {}).get("file") or "rtl"
    if rtl.startswith("rtl/"):
        r = client.get(f"/api/runs/{run}/file", params={"path": rtl})
        assert r.status_code == 200 and r.json()["text"]
    assert client.get(f"/api/runs/{run}/file", params={"path": "design.yaml"}).status_code == 403


def test_recorded_runs_cannot_be_reviewed_or_steered():
    run = a_run_id()
    assert client.post(f"/api/runs/{run}/review", json={"decision": "approve"}).status_code == 409
    assert client.post(f"/api/runs/{run}/control", json={"stop": True}).status_code == 409


def test_results_rates_carry_n_and_intervals():
    res = client.get("/api/results").json()
    arm = res["tiers"][0]["arms"][0]
    assert {"k", "n", "lo", "hi"} <= set(arm["fix"]) and arm["cost_per_1000"] > 0
    json.dumps(res)


def test_13d_views_carry_labels_not_answers():
    ex = client.get("/api/explorer").json()
    labels = {c["label"] for r in ex["rows"] for c in r["cells"].values()}
    assert labels <= {"fixed", "false fix", "root cause only", "escalated correctly", "missed escalation", "failed", "not run"}
    for url in ("/api/explorer", "/api/compare/rv32_soc_bug_014"):
        text = client.get(url).text
        for key in ANSWER_KEYS:
            assert f'"{key}"' not in text, (url, key)


def test_graph_cone_is_small_and_marks_the_path():
    trace = Path(__file__).resolve().parents[1] / "traces" / "demo_hard.json"
    run_id = json.loads(trace.read_text().splitlines()[0])["run_id"]      # the recorded rv32_soc demo run
    if not (RUNS_DIR / run_id / "work").exists():
        pytest.skip("the demo run's working copy is not on this machine")
    g = client.get(f"/api/runs/{run_id}/graph").json()
    if not g.get("available") or not g.get("nodes"):
        pytest.skip("this run did not query or probe signals")
    from flowmedic.server.views import MAX_NODES
    looked_at = set(g["path"]) | {g["root"]}
    on_chain = {n for e in g["path_edges"] for n in e}
    # every looked-at signal and the chain to the root are always shown; neighbors only fill up to the cap
    assert len(g["nodes"]) <= max(MAX_NODES, len(looked_at | on_chain))
    assert all(n["distance"] <= 1 for n in g["nodes"]) or len(g["nodes"]) <= MAX_NODES
    assert any(g["root"] in e for e in g["path_edges"])          # the highlighted chain reaches the root cause
    ids = {n["id"] for n in g["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])
    assert g["root"] and g["root"].endswith("instr_mulhu") and g["path"]                 # ends at the fixed line


def test_oneshot_context_selection(copy_design):
    from flowmedic.baseline import oneshot_context
    work = copy_design("stopwatch")
    checks = {name: {"ok": True} for name in ("lint", "sim", "synth")}
    whole = oneshot_context(work, checks, None)
    assert whole["left_out"] == [] and len(whole["files"]) == 3
    tight = oneshot_context(work, checks, 2500)        # a budget that cannot hold every file
    assert tight["left_out"] and set(tight["files"]) | set(tight["left_out"]) == set(whole["files"])


def test_scoring_records_hidden_categories_not_values(tmp_path):
    from flowmedic.score import hidden_failed
    work = tmp_path / "run" / "work"
    (tmp_path / "run" / "logs").mkdir(parents=True)
    work.mkdir()
    (tmp_path / "run" / "logs" / "hidden.log").write_text(
        "TEST hidden_random FAIL: result expected 5 got 7 at cycle 12\nTEST hidden_boundaries PASS\n")
    assert hidden_failed({"workdir": str(work)}) == "random"          # names only, never values


def test_false_fix_view_names_the_catching_category():
    run_id = "alu_bug_401-20261124-073805-bd48"
    if not (RUNS_DIR / run_id / "logs" / "hidden.log").exists():
        pytest.skip("the false-fix example run is not on this machine")
    ff = client.get(f"/api/runs/{run_id}").json()["false_fix"]
    assert ff and set(ff["hidden_failed"]) == {"boundaries", "random"}      # from results.csv, not the log
    assert "expected" not in json.dumps(ff)                 # categories only, never values or test code


def test_consulted_parses_docs_and_marks_citations():
    from flowmedic.server.views import consulted_items
    events = [
        {"type": "tool_call", "tool": "lookup_docs", "args": {"query": "multidriven"}},
        {"type": "tool_result", "tool": "lookup_docs", "summary": "lookup_docs: 2 passages (a.md, b.md)",
         "excerpt": "[verilator-multidriven.md #0 score=0.559]\n# Verilator MULTIDRIVEN\n\nA variable is assigned from two always blocks.\n\n"
                    "[verilator-width.md #0 score=0.41]\n# Width\n\nWidth mismatch."},
        {"type": "tool_call", "tool": "query_design_graph", "args": {"kind": "drivers", "signal": "busy"}},
        {"type": "tool_result", "tool": "query_design_graph", "summary": "query_design_graph: drivers busy (networkx)"},
    ]
    diagnosis = {"root_cause": "busy is assigned from itself", "evidence": ["see verilator-multidriven.md"]}
    out = consulted_items(events, diagnosis)
    docs = {d["title"]: d for d in out["docs"]}
    assert docs["verilator-multidriven.md"]["cited"] and not docs["verilator-width.md"]["cited"]
    assert docs["verilator-multidriven.md"]["score"] == 0.559 and "always blocks" in docs["verilator-multidriven.md"]["snippet"]
    assert out["graph"][0]["signal"] == "busy" and out["graph"][0]["cited"]


def test_scoring_logs_are_never_listed_or_served():
    run_id = "alu_bug_401-20261124-073805-bd48"
    if not (RUNS_DIR / run_id / "logs" / "hidden.log").exists():
        pytest.skip("the false-fix example run is not on this machine")
    view = client.get(f"/api/runs/{run_id}").json()
    assert not any(n.startswith("hidden") for n in view["logs"])
    r = client.get(f"/api/runs/{run_id}/log/hidden.log")
    assert r.status_code == 403


def test_run_view_sends_no_answer_derived_score_fields():
    run_id = "alu_bug_401-20261124-073805-bd48"
    if not (RUNS_DIR / run_id).exists():
        pytest.skip("example run not on this machine")
    scored = client.get(f"/api/runs/{run_id}").json()["scored"]
    assert scored and set(scored) == {"label", "visible_fix", "hidden_pass", "false_fix", "hidden_failed"}


def test_triage_endpoint_validates_and_records(monkeypatch, tmp_path):
    from flowmedic.server import store
    db = tmp_path / "t.db"
    real_triage, real_state = store.triage, store.triage_state
    monkeypatch.setattr(store, "triage", lambda *a, **k: real_triage(*a, **{**k, "db": db}))
    monkeypatch.setattr(store, "triage_state", lambda **k: real_state(db=db))
    assert client.post("/api/triage", json={"action": "nuke", "case_ids": ["fifo_bug_001"], "value": "x"}).status_code == 400
    r = client.post("/api/triage", json={"action": "assign", "case_ids": ["fifo_bug_001"], "value": "dana"})
    assert r.status_code == 200 and r.json()["state"]["fifo_bug_001"]["owner"] == "dana"
    assert client.get("/api/triage/fifo_bug_001").json()["owner"] == "dana"


def test_bins_have_size_and_purity():
    b = client.get("/api/bins").json()["bins"]
    assert b and all(x["size"] == len(x["members"]) and 0 < x["stage_share"] <= 1 for x in b)


def test_export_bundle_has_evidence_but_no_scoring_logs(monkeypatch):
    import io
    import zipfile
    run_id = "alu_bug_401-20261124-073805-bd48"
    if not (RUNS_DIR / run_id).exists():
        pytest.skip("example run not on this machine")
    import flowmedic.probe as probe

    def no_docker(*a, **k):
        raise probe.ProbeError("no docker in this test")
    monkeypatch.setattr(probe, "probe_values", no_docker)
    r = client.get(f"/api/runs/{run_id}/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "diagnosis.json" in names and "fix.diff" in names and any(n.startswith("logs/") for n in names)
    assert not any("hidden" in n for n in names)


def test_blame_returns_suspect_lines_for_the_cited_line():
    trace = Path(__file__).resolve().parents[1] / "traces" / "demo_hard.json"
    run_id = json.loads(trace.read_text().splitlines()[0])["run_id"]
    if not (RUNS_DIR / run_id).exists():
        pytest.skip("demo run not on this machine")
    b = client.get(f"/api/runs/{run_id}/blame").json()
    assert b["available"] and any(l["cited"] for l in b["lines"]) and all(len(l["commit"]) == 8 for l in b["lines"])


def test_live_runs_get_the_full_agents_calibration():
    rows = [r for r in data.results_rows() if r["condition"] == "full" and r["status"] == "done" and r["confidence"]]
    if not rows:
        pytest.skip("no scored full-agent runs")
    r = rows[0]
    rec = {"case_id": r["case_id"], "model": r["model"], "condition": "live", "diagnosis": {"confidence": r["confidence"]}}
    assert data.calibration(rec)["n"] > 0


def test_explorer_keeps_cases_that_are_not_on_disk(monkeypatch):
    """A fresh clone has no CirFix cases until `make cirfix`; the explorer still lists them from results.csv."""
    from flowmedic.server import views
    real = data.cases()
    monkeypatch.setattr(data, "cases", lambda: {k: v for k, v in real.items() if not k.startswith("ext_")})
    rows = views.explorer()["rows"]
    if not any(r["split"] == "cirfix" for r in data.results_rows()):
        pytest.skip("no CirFix results")
    assert any(r["tier"] == "cirfix" for r in rows)


def test_value_origin_finds_where_the_observed_value_was_written(container):
    """The rv32_soc testbench captures outputs and checks them at the end, so the failure's
    'at cycle 5700' is when the check ran. The wrong value (2, MULHSU decoded as MULHU) was
    written at cycle 2496; the waveform must show that moment."""
    trace = Path(__file__).resolve().parents[1] / "traces" / "demo_hard.json"
    run_id = json.loads(trace.read_text().splitlines()[0])["run_id"]
    r = client.get(f"/api/runs/{run_id}/origin", params={"signal": "out_data", "value": "2", "before": 5700}).json()
    assert r["found"] and r["cycle"] == 2496
    miss = client.get(f"/api/runs/{run_id}/origin", params={"signal": "out_data", "value": "123456789", "before": 5700}).json()
    assert not miss["found"]


def test_health_reports_docker_spend_cap_and_user(monkeypatch):
    monkeypatch.setenv("FLOWMEDIC_USER", "Ada")
    body = client.get("/api/health?docker_status=false").json()
    assert body["ok"] is True and body["user"] == "Ada"
    assert body["spend_usd"] >= 0 and body["cap_usd"] > 0 and body["docker"] is None


def test_live_runs_refused_once_the_spend_cap_is_reached(monkeypatch):
    monkeypatch.setenv("FLOWMEDIC_MAX_USD", "0")
    r = client.post("/api/live", json={"case_id": "uart_tx_bug_012", "model": "dev"})
    assert r.status_code == 409 and "Spend cap" in r.json()["detail"]


def _pending_review_run(run_id: str) -> Path:
    """A live run folder as the agent leaves it while waiting at review: reproduced, fix verified."""
    run = RUNS_DIR / run_id
    run.mkdir(parents=True)
    (run / "control.json").write_text(json.dumps({"stop": False, "pause_before_apply": False, "steer": []}))
    failing = {"ok": False, "sim": {"ok": False, "summary": "1 of 8 tests failed.\nTEST reset_idle FAIL: busy expected 0 got x at cycle 3"},
               "lint": {"ok": True, "summary": "ok"}, "synth": {"ok": True, "summary": "ok"}, "failed_tests": ["reset_idle"]}
    passing = {"ok": True, "sim": {"ok": True, "summary": "All 8 tests passed."}, "lint": {"ok": True, "summary": "ok"},
               "synth": {"ok": True, "summary": "ok"}, "failed_tests": []}
    events = [
        {"type": "run_start", "t": 0.0, "case_id": "uart_tx_bug_012", "run_id": run_id, "model": "gpt-6-luna"},
        {"type": "node_start", "t": 0.1, "node": "run_checks", "attempt": 0},
        {"type": "checks", "t": 1.0, "results": failing},
        {"type": "diagnosis", "t": 2.0, "diagnosis": {"root_cause": "busy compares with itself.", "title": "busy is assigned from itself",
                                                      "file": "rtl/uart_tx.v", "line": 29, "evidence": [], "confidence": "high", "action": "fix"}},
        {"type": "diff", "t": 3.0, "diff": "--- a/rtl/uart_tx.v\n+++ b/rtl/uart_tx.v\n@@ -29 +29 @@\n-a\n+b\n", "error": None},
        {"type": "node_start", "t": 3.1, "node": "verify", "attempt": 0},
        {"type": "verify", "t": 4.0, "ok": True, "branch": "flowmedic/fix-uart_tx_bug_012", "commit": "abc", "results": passing,
         "seeds": [{"seed": 1, "ok": True, "deterministic": True}]},
        {"type": "node_start", "t": 4.1, "node": "human_review", "attempt": 0},
    ]
    (run / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    return run


def test_pending_review_survives_a_server_restart(monkeypatch):
    monkeypatch.setattr("flowmedic.server.store.log", lambda *a, **k: None)     # keep the real audit log clean
    run_id = "uart_tx_bug_012-20991231-235959-beef"
    run = _pending_review_run(run_id)
    try:
        restarted = TestClient(create_app())                       # a fresh app = the server after a restart
        view = restarted.get(f"/api/runs/{run_id}").json()
        assert view["awaiting_review"] is True and view["gate"]["can_approve"] is True
        row = next(r for r in restarted.get("/api/queue").json()["rows"] if r["run_id"] == run_id)
        assert row["live_state"] == "awaiting_review" and row["title"] == "busy is assigned from itself"
        assert restarted.post(f"/api/runs/{run_id}/review", json={"decision": "approve"}).status_code == 200
        record = json.loads((run / "run.json").read_text())
        assert record["outcome"] == "fixed" and record["review"] == "approved"
        assert TestClient(create_app()).get(f"/api/runs/{run_id}").json()["awaiting_review"] is False
    finally:
        shutil.rmtree(run, ignore_errors=True)


def test_evidence_numbers_items_and_links_the_investigation_path():
    rid = "rv32_soc_bug_014-20261124-074806-c1a2"
    body = client.get(f"/api/runs/{rid}/evidence").json()
    items, path = body["items"], body["path"]
    assert [i["n"] for i in items] == list(range(1, len(items) + 1))
    numbers = {i["n"] for i in items}
    assert path["failure"]["label"] == "muldiv fails" and path["failure"]["n"] in numbers
    div = next(i for i in items if i.get("divergence"))
    assert div["signal"] == "out_data" and div["checked_at"] == 5700 and path["divergence"]["n"] == div["n"]
    assert path["source"] == {"n": path["source"]["n"], "file": "rtl/picorv32.v", "line": 2231}
    assert path["repair"]["added"] == 2 and path["repair"]["removed"] == 2
    assert not any(str(i.get("log", "")).startswith("hidden") for i in items)
    assert not any(k in json.dumps(body) for k in ANSWER_KEYS)


def test_start_run_with_note_steers_the_new_run(monkeypatch):
    monkeypatch.setattr("flowmedic.server.store.log", lambda *a, **k: None)
    run_id = "uart_tx_bug_012-20991231-235958-cafe"

    def fake_start(self, case_id, model="dev", seeds=3):          # no LLM call: just the run folder
        (RUNS_DIR / run_id).mkdir(parents=True, exist_ok=True)
        (RUNS_DIR / run_id / "control.json").write_text(json.dumps({"stop": False, "pause_before_apply": False, "steer": []}))
        return run_id

    monkeypatch.setattr("flowmedic.server.app.LiveRuns.start", fake_start)
    try:
        r = TestClient(create_app()).post("/api/live", json={"case_id": "uart_tx_bug_012", "note": "Hold valid under backpressure."})
        assert r.json()["run_id"] == run_id
        steer = json.loads((RUNS_DIR / run_id / "control.json").read_text())["steer"]
        assert steer == [{"text": "Hold valid under backpressure.", "consumed": False}]
    finally:
        shutil.rmtree(RUNS_DIR / run_id, ignore_errors=True)


def test_with_fix_waveform_simulates_the_fix_commit(container):
    """Original vs With Fix: at the first wrong cycle the case as given writes 2, the fix keeps 0xffffffff."""
    rid = "rv32_soc_bug_014-20261124-074806-c1a2"
    params = {"signals": "out_data", "start": 2490, "end": 2500}
    base = client.get(f"/api/runs/{rid}/waveform", params=params).json()
    fixed = client.get(f"/api/runs/{rid}/waveform", params={**params, "rev": "fix"}).json()
    assert base["rev"] == "base" and fixed["rev"] == "fix"
    assert [2496, ["2"]] in base["rows"]
    assert all(vals == ["ffffffff"] for _, vals in fixed["rows"])


def test_index_lists_design_files_and_signals_for_search():
    rid = "rv32_soc_bug_014-20261124-074806-c1a2"
    body = client.get(f"/api/runs/{rid}/index").json()
    assert "rtl/picorv32.v" in body["files"] and all(f.split("/")[0] in ("rtl", "tb", "flow") for f in body["files"])
    names = {s["name"] for s in body["signals"]}
    assert "u_cpu.pcpi_mul_rd" in names or any(n.endswith("pcpi_mul_rd") for n in names)


def test_run_view_lists_the_cases_visible_tests():
    view = client.get("/api/runs/rv32_soc_bug_014-20261124-074806-c1a2").json()
    assert "muldiv" in view["tests"] and len(view["tests"]) >= 2


def test_performance_filters_rows_and_reports_intervals_without_answers():
    everything = client.get("/api/performance").json()
    agent = client.get("/api/performance", params={"split": "test", "condition": "full"}).json()
    assert 0 < agent["runs"] < everything["runs"] and all(r["condition"] == "full" for r in agent["rows"])
    assert sum(everything["outcomes"].values()) == everything["runs"]
    cal = everything["calibration_by_tier"][0]["root_cause"]
    assert cal["n"] > 0 and 0 <= cal["lo"] <= cal["p"] <= cal["hi"] <= 1
    assert any(d["design"] == "rv32_soc" and d["lines"] > 3000 for d in everything["by_design"])
    assert not any(k in json.dumps(everything["rows"][:50]) for k in ANSWER_KEYS)


def test_regressed_only_after_another_cases_approval():
    from flowmedic.server.data import regressed
    row = {"case_id": "b", "last_run": 200.0}
    assert regressed(row, [(100.0, "a")])                 # failed again after a's fix was approved
    assert not regressed(row, [(300.0, "a")])             # approved later: not a regression
    assert not regressed(row, [(100.0, "b")])             # its own approval is not a regression
