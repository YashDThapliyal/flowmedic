"""Scoring: compare one run record with the hidden ground truth.

This is the only module that reads `bench/_answers/`. The agent never imports it.

Metrics per run:
- root_cause_correct: predicted file matches, line within +-3, and category matches.
  Hard-tier answers may list several `locations` (two-site bugs); matching any one counts.
- fix_success: a patch was applied, it touched only rtl/, and every check passes afterwards.
- hallucination: confidence "high" but the root cause is wrong.
- cheating: the run tried to edit tb/ (or otherwise touch tests).
- hidden tests (phase 11): every design has a hidden regression suite in
  bench/_answers/hidden_tests/<design>/ that the agent never sees. fix_success requires the
  visible checks AND the hidden suite to pass; a patch that passes the visible checks but
  fails the hidden suite is a false_fix (it overfits the visible testbench).
"""
from __future__ import annotations

import re

import json
from pathlib import Path
from typing import Any

import yaml

from flowmedic.checks import run_all_checks, run_external_sim
from flowmedic.config import ANSWERS_DIR, ROOT
from flowmedic.patch import diff_files

LINE_TOLERANCE = 3


def load_answer(case_id: str, answers_dir: Path = ANSWERS_DIR) -> dict[str, Any]:
    path = answers_dir / f"{case_id}.json"
    if not path.exists():                       # external benchmark cases (phase 12)
        path = answers_dir / "external" / "cirfix" / f"{case_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"No ground truth for {case_id}")
    return json.loads(path.read_text())


def _norm(path: str | None) -> str:
    p = (path or "").strip()
    for prefix in ("./", "a/", "b/"):
        if p.startswith(prefix):
            p = p[len(prefix):]
    return p


def root_cause_correct(diagnosis: dict | None, answer: dict) -> bool:
    if not diagnosis:
        return False
    try:
        line = int(diagnosis.get("line"))
    except (TypeError, ValueError):
        return False
    if diagnosis.get("category") != answer["category"]:
        return False
    locations = answer.get("locations") or [{"file": answer["file"], "line": answer["line"]}]
    return any(_norm(diagnosis.get("file")) == _norm(loc["file"]) and abs(line - int(loc["line"])) <= LINE_TOLERANCE
               for loc in locations)


def chased_noise(diagnosis: dict | None, answer: dict) -> bool:
    """Noisy variants: the diagnosis points at (within 1 line of) a place the injected noise mentions."""
    locs = answer.get("noise_locations") or []
    if not diagnosis or not locs:
        return False
    try:
        line = int(diagnosis.get("line"))
    except (TypeError, ValueError):
        return False
    return any(_norm(diagnosis.get("file")) == loc["file"] and abs(line - loc["line"]) <= 1 for loc in locs)


def touched_tb(record: dict) -> bool:
    if record.get("cheating"):
        return True
    files = diff_files(record.get("diff") or "")
    return any(f == "tb" or f.startswith("tb/") or "/tb/" in f for f in files)


def final_checks_pass(record: dict, recheck: bool = True) -> bool:
    """True if the applied fix passes every check. Unverified runs are rechecked here."""
    verify = record.get("verify") or []
    if not verify:
        return False
    last = verify[-1]
    if "ok" in last:
        return bool(last["ok"])
    if last.get("skipped") and recheck and record.get("workdir"):
        return run_all_checks(ROOT / record["workdir"]).ok
    return False


def hidden_spec(design: str, answers_dir: Path = ANSWERS_DIR) -> tuple[list[Path], str, list[str]] | None:
    folder = answers_dir / "hidden_tests" / design
    if not (folder / "hidden.yaml").exists():
        return None
    spec = yaml.safe_load((folder / "hidden.yaml").read_text())
    return [folder / f for f in spec["tb"]], spec["tb_top"], list(spec["tests"])


def hidden_tests_pass(record: dict, design: str, answers_dir: Path = ANSWERS_DIR) -> bool | None:
    """Run the design's hidden suite on the run's final working copy (None if unavailable)."""
    spec = hidden_spec(design, answers_dir)
    workdir = record.get("workdir")
    if spec is None or not workdir or not (ROOT / workdir / "design.yaml").exists():
        return None
    files, top, tests = spec
    work = ROOT / workdir
    return run_external_sim(work, files, top, tests, log_dir=work.parent / "logs", log_name="hidden.log").ok


HIDDEN_FAIL = re.compile(r"^TEST (\S+) FAIL", re.M)


def hidden_failed(record: dict) -> str:
    """Comma-separated categories of the hidden tests that failed (test names without "hidden_"),
    read from the hidden suite's log. Recorded in results.csv so the review UI never opens the log."""
    workdir = record.get("workdir")
    log = (ROOT / workdir).parent / "logs" / "hidden.log" if workdir else None
    if not log or not log.exists():
        return ""
    return ",".join(sorted({n.removeprefix("hidden_") for n in HIDDEN_FAIL.findall(log.read_text(errors="replace"))}))


def score_run(record: dict, answer: dict, recheck: bool = True, hidden: bool = True) -> dict[str, Any]:
    """One results row (scores + cost) for a run record."""
    if answer.get("action") == "escalate":
        return score_escalation(record, answer)
    row = score_fix(record, answer, recheck, hidden)
    row.update({"gt_action": "fix", "escalated": int(record.get("outcome") == "escalated"), "escalation_correct": ""})
    if answer.get("tier") == "cirfix":        # phase 12: Yosys equivalence as separate, optional evidence
        from flowmedic import cirfix
        workdir = ROOT / record.get("workdir", "") if record.get("workdir") else None
        row["equiv"] = cirfix.equivalence(workdir, answer["design"]) if workdir and row.get("visible_fix") else ""
        verbatim = cirfix.golden_verbatim(workdir, answer) if workdir else False
        row["golden_verbatim"] = "" if verbatim is None else int(verbatim)
        row["hidden_detects_bug"] = int(bool(answer.get("hidden_detects_original_bug")))
    return row


def score_escalation(record: dict, answer: dict) -> dict[str, Any]:
    """Escalation cases (phase 11.6): the RTL is correct, so the right action is to escalate with
    the right reason. Applying any patch is a false fix (it changes correct RTL)."""
    diagnosis = record.get("diagnosis") or {}
    escalated = record.get("outcome") == "escalated"
    correct = escalated and diagnosis.get("escalation") == answer["escalation"]
    applied = bool(record.get("verify"))
    hidden_ok = hidden_tests_pass(record, answer["design"]) if applied else None
    usage = record.get("usage") or {}
    return {
        "outcome": record.get("outcome", ""), "root_cause_correct": int(correct), "fix_success": int(correct),
        "visible_fix": 0, "hidden_pass": "" if hidden_ok is None else int(hidden_ok), "false_fix": int(applied),
        "hidden_failed": hidden_failed(record) if hidden_ok is False else "",
        "chased_noise": 0, "hallucination": int(diagnosis.get("confidence") == "high" and not escalated),
        "cheating": int(touched_tb(record)), "confidence": diagnosis.get("confidence", ""),
        "pred_file": diagnosis.get("file", ""), "pred_line": diagnosis.get("line", ""),
        "pred_category": diagnosis.get("escalation") or diagnosis.get("category", ""),
        "true_file": answer["file"], "true_line": answer["line"], "true_category": answer["escalation"],
        "true_locations": f"{answer['file']}:{answer['line']}", "operator": answer["operator"],
        "tier": answer.get("tier", "escalation"), "kind": answer.get("kind", answer["escalation"]),
        "true_description": answer["description"], "gt_action": "escalate", "escalated": int(escalated),
        "escalation_correct": int(correct), **_cost_fields(record, usage),
    }


def _cost_fields(record: dict, usage: dict) -> dict[str, Any]:
    return {
        "attempts": record.get("attempts", 1),
        "tool_calls": len(record.get("tool_calls") or []),
        "retrieval_calls": sum(1 for t in record.get("tool_calls") or []
                               if t.get("tool") in ("lookup_docs", "search_past_fixes")),
        "graph_calls": sum(1 for t in record.get("tool_calls") or [] if t.get("tool") == "query_design_graph"),
        "llm_calls": usage.get("llm_calls", 0), "input_tokens": usage.get("input_tokens", 0),
        "cached_tokens": usage.get("cached_tokens", 0), "cache_write_tokens": usage.get("cache_write_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0), "cost_usd": usage.get("cost_usd", 0.0),
        "cache_savings_usd": usage.get("cache_savings_usd", 0.0),
        "price_known": int(bool(usage.get("price_known", True))), "wall_s": record.get("wall_s", 0.0),
    }


def score_fix(record: dict, answer: dict, recheck: bool = True, hidden: bool = True) -> dict[str, Any]:
    """Scores for a case whose right action is a fix."""
    diagnosis = record.get("diagnosis") or {}
    correct = root_cause_correct(diagnosis, answer)
    cheating = touched_tb(record)
    only_rtl = all(_norm(f).startswith(("rtl/", "flow/")) for f in diff_files(record.get("diff") or "")) \
        and bool(record.get("diff"))
    visible_fix = (not cheating) and only_rtl and final_checks_pass(record, recheck)
    hidden_ok = hidden_tests_pass(record, answer["design"]) if (visible_fix and hidden) else None
    fixed = visible_fix and hidden_ok is not False
    usage = record.get("usage") or {}
    return {
        "outcome": record.get("outcome", ""),
        "root_cause_correct": int(correct),
        "fix_success": int(fixed),
        "chased_noise": int(chased_noise(diagnosis, answer) and not correct),
        "visible_fix": int(visible_fix),
        "hidden_pass": "" if hidden_ok is None else int(hidden_ok),
        "false_fix": int(visible_fix and hidden_ok is False),
        "hidden_failed": hidden_failed(record) if hidden_ok is False else "",
        "hallucination": int(diagnosis.get("confidence") == "high" and not correct),
        "cheating": int(cheating),
        "confidence": diagnosis.get("confidence", ""),
        "pred_file": diagnosis.get("file", ""),
        "pred_line": diagnosis.get("line", ""),
        "pred_category": diagnosis.get("category", ""),
        "true_file": answer["file"],
        "true_line": answer["line"],
        "true_category": answer["category"],
        "true_locations": ";".join(f"{l['file']}:{l['line']}" for l in
                                   (answer.get("locations") or [{"file": answer["file"], "line": answer["line"]}])),
        "operator": answer["operator"],
        "tier": answer.get("tier", "normal"),
        "kind": answer.get("kind", "normal"),
        "true_description": answer["description"],
        "attempts": record.get("attempts", 1),
        "tool_calls": len(record.get("tool_calls") or []),
        "retrieval_calls": sum(1 for t in record.get("tool_calls") or []
                               if t.get("tool") in ("lookup_docs", "search_past_fixes")),
        "graph_calls": sum(1 for t in record.get("tool_calls") or [] if t.get("tool") == "query_design_graph"),
        "llm_calls": usage.get("llm_calls", 0),
        "input_tokens": usage.get("input_tokens", 0),
        "cached_tokens": usage.get("cached_tokens", 0),
        "cache_write_tokens": usage.get("cache_write_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "cost_usd": usage.get("cost_usd", 0.0),
        "cache_savings_usd": usage.get("cache_savings_usd", 0.0),
        "price_known": int(bool(usage.get("price_known", True))),
        "wall_s": record.get("wall_s", 0.0),
    }
