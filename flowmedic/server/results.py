"""The Results page's data: the report's numbers as JSON (every rate with k, n and a 95% Wilson interval)."""
from __future__ import annotations

from collections import defaultdict

from flowmedic.compare import ARMS, BIG, CHEAP, TIERS, mcnemar_exact, wilson
from flowmedic.server.data import results_rows

CONFIDENCES = ("high", "medium", "low")


def _rate(values: list[int]) -> dict:
    n, k = len(values), sum(values)
    lo, hi = wilson(k, n) if n else (0.0, 0.0)
    return {"k": k, "n": n, "p": (k / n) if n else None, "lo": lo, "hi": hi}


def _i(v: str) -> int:
    return 1 if str(v) in ("1", "1.0", "True") else 0


def _f(v: str) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def tiers(rows: list[dict]) -> list[dict]:
    out = []
    for tier in TIERS:
        arms = []
        for label, model, cond in ARMS:
            g = [r for r in rows if r["split"] == "test" and r["tier"] == tier and r["model"] == model
                 and r["condition"] == cond and r["status"] == "done"]
            if not g:
                continue
            cost = sum(_f(r["cost_usd"]) for r in g) / len(g)
            arms.append({"label": label, "model": model, "condition": cond, "fix": _rate([_i(r["fix_success"]) for r in g]),
                         "root_cause": _rate([_i(r["root_cause_correct"]) for r in g]),
                         "false_fix": _rate([_i(r["false_fix"]) for r in g]), "cost_per_case": cost,
                         "cost_per_1000": cost * 1000})
        if not arms:
            continue
        verdict = None
        a = {r["case_id"]: _i(r["fix_success"]) for r in rows if r["split"] == "test" and r["tier"] == tier
             and r["model"] == CHEAP and r["condition"] == "full" and r["status"] == "done"}
        b = {r["case_id"]: _i(r["fix_success"]) for r in rows if r["split"] == "test" and r["tier"] == tier
             and r["model"] == BIG and r["condition"] == "oneshot" and r["status"] == "done"}
        common = sorted(set(a) & set(b))
        if common:
            only_a = sum(1 for c in common if a[c] and not b[c])
            only_b = sum(1 for c in common if b[c] and not a[c])
            verdict = {"n": len(common), "only_cheap_agent": only_a, "only_big_oneshot": only_b,
                       "p": mcnemar_exact(only_a, only_b)}
        out.append({"tier": tier, "arms": arms, "verdict": verdict, "small_sample": arms[0]["fix"]["n"] < 10})
    return out


def calibration(rows: list[dict]) -> list[dict]:
    """Root-cause accuracy by stated confidence (test split, the two main agents)."""
    out = []
    for model in (BIG, CHEAP):
        for conf in CONFIDENCES:
            g = [r for r in rows if r["split"] == "test" and r["model"] == model and r["condition"] == "full"
                 and r["confidence"] == conf and r["status"] == "done"]
            if g:
                out.append({"model": model, "confidence": conf, "root_cause": _rate([_i(r["root_cause_correct"]) for r in g])})
    return out


def cirfix(rows: list[dict]) -> list[dict]:
    out = []
    for label, model, cond in ARMS[:4]:
        g = [r for r in rows if r["split"] == "cirfix" and r["model"] == model and r["condition"] == cond
             and r["status"] == "done"]
        if g:
            out.append({"label": label, "plausible": _rate([_i(r["visible_fix"]) for r in g]),
                        "correct": _rate([_i(r["fix_success"]) for r in g]),
                        "false_fix": _rate([_i(r["false_fix"]) for r in g]),
                        "cost_per_case": sum(_f(r["cost_usd"]) for r in g) / len(g)})
    return out


def totals(rows: list[dict]) -> dict:
    by_model: dict[str, float] = defaultdict(float)
    for r in rows:
        by_model[r["model"]] += _f(r["cost_usd"])
    return {"runs": len(rows), "spend_usd": sum(by_model.values()),
            "cache_saved_usd": sum(_f(r["cache_savings_usd"]) for r in rows), "by_model": dict(by_model)}


def results() -> dict:
    rows = results_rows()
    return {"tiers": tiers(rows), "calibration": calibration(rows), "cirfix": cirfix(rows), "totals": totals(rows),
            "models": {"big": BIG, "cheap": CHEAP}}


# ---------------------------------------------------------------- Performance view (V3)

PERF_TIERS = ("normal", "hard", "scale", "e2e", "flow", "escalation", "noisy", "cirfix")
CONDITION_LABEL = {"full": "Agent", "oneshot": "One-shot", "oneshot_ctx": "One-shot, 24k context", "no_retrieval": "Agent, no retrieval",
                   "no_verify": "Agent, no verify", "with_memory": "Agent + memory", "with_graph": "Agent + design graph",
                   "full_base": "Agent (baseline prompt)", "full_rep2": "Agent (repeat 2)", "full_rep3": "Agent (repeat 3)"}


def _design_lines() -> dict[str, int]:
    from flowmedic.config import DESIGNS_DIR
    out = {}
    for d in sorted(DESIGNS_DIR.iterdir()) if DESIGNS_DIR.exists() else []:
        rtl = d / "rtl"
        if rtl.is_dir():
            out[d.name] = sum(len(p.read_text(errors="replace").splitlines()) for p in rtl.glob("*.v"))
    return out


def performance(split: str = "", model: str = "", condition: str = "", design: str = "") -> dict:
    """Filtered benchmark views for the Performance screen. Every rate carries k, n and a 95% Wilson
    interval; rows carry only public outcome labels (never answers), and whether a replay exists."""
    from flowmedic.config import RUNS_DIR
    from flowmedic.server.views import outcome_label
    every = [r for r in results_rows() if r.get("status") == "done"]
    rows = [r for r in every if (not split or r["split"] == split) and (not model or r["model"] == model)
            and (not condition or r["condition"] == condition) and (not design or r["design"] == design)]
    outcomes = defaultdict(int)
    for r in rows:
        outcomes[r.get("outcome") or "unknown"] += 1
    calib = []
    for tier in PERF_TIERS:
        for conf in CONFIDENCES:
            g = [r for r in rows if r["tier"] == tier and r["confidence"] == conf and r.get("gt_action") != "escalate"]
            if g:
                calib.append({"tier": tier, "confidence": conf, "root_cause": _rate([_i(r["root_cause_correct"]) for r in g])})
    lines = _design_lines()
    by_design = []
    for d in sorted({r["design"] for r in rows}, key=lambda d: (lines.get(d, 10**9), d)):
        g = [r for r in rows if r["design"] == d]
        by_design.append({"design": d, "lines": lines.get(d), "fix": _rate([_i(r["fix_success"]) for r in g]),
                          "cost_per_case": sum(_f(r["cost_usd"]) for r in g) / len(g)})
    table = [{"case_id": r["case_id"], "design": r["design"], "tier": r["tier"], "split": r["split"], "condition": r["condition"],
              "condition_label": CONDITION_LABEL.get(r["condition"], r["condition"]), "model": r["model"], "outcome": r.get("outcome", ""),
              "label": outcome_label(r), "cost_usd": _f(r["cost_usd"]), "wall_s": _f(r["wall_s"]), "run_id": r["run_id"],
              "replay": (RUNS_DIR / r["run_id"] / "events.jsonl").exists()} for r in rows]
    return {
        "filters": {"split": split, "model": model, "condition": condition, "design": design},
        "options": {"split": sorted({r["split"] for r in every}), "model": sorted({r["model"] for r in every}),
                    "condition": sorted({r["condition"] for r in every}), "design": sorted({r["design"] for r in every})},
        "condition_labels": CONDITION_LABEL,
        "runs": len(rows), "spend_usd": round(sum(_f(r["cost_usd"]) for r in rows), 2),
        "outcomes": dict(sorted(outcomes.items(), key=lambda kv: -kv[1])),
        "calibration_by_tier": calib, "by_design": by_design, "rows": table,
    }
