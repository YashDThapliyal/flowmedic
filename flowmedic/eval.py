"""Run the benchmark and record one results row per (case, condition, model).

    python -m flowmedic.eval --split dev --conditions oneshot,full --model dev
    make eval SPLIT=test CONDITIONS=oneshot,full MODEL=main

- Conditions run one after another (all cases of a condition back to back, which keeps the
  provider's prompt cache warm); cases within a condition run with limited concurrency.
- Resumable: rows already in results/results.csv with status "done" are skipped (unless --rerun).
- One shared Usage enforces FLOWMEDIC_MAX_USD for the whole invocation. Once it is reached,
  remaining rows are written with status "skipped_budget" (rerun later to fill them in).
- The response cache is off for the test split (final numbers) and on for dev, unless set.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import fcntl
import json
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from flowmedic import score
from flowmedic.agent.graph import CORE_TOOLS, FULL_TOOLS, GRAPH_TOOLS, MEMORY_TOOLS, run_case
from flowmedic.baseline import run_oneshot
from flowmedic.config import BENCH_DIR, RESULTS_DIR, ROOT, get_settings, resolve_model
from flowmedic.llm import Usage

RESULTS_CSV = RESULTS_DIR / "results.csv"
DEFAULT_WORKERS = 4

# Agent tool sets per condition (SPEC 6 / phase 7):
#   full          = core EDA/file tools + docs retrieval (memory off)
#   no_retrieval  = core tools only (no docs, no past fixes)
#   no_verify     = full, but the fix is applied without rerunning checks (scored afterwards)
#   with_memory   = full + past-fix memory built from the dev split
#   with_graph    = full + query_design_graph (phase 9)
CONDITIONS: dict[str, dict[str, Any]] = {
    "oneshot": {"kind": "oneshot"},                       # whole design in the prompt (unlimited)
    "oneshot_ctx": {"kind": "oneshot", "context": True},  # FLOWMEDIC_ONESHOT_CONTEXT_TOKENS budget
    "full": {"kind": "agent", "enabled_tools": FULL_TOOLS},
    "no_retrieval": {"kind": "agent", "enabled_tools": CORE_TOOLS},
    "no_verify": {"kind": "agent", "enabled_tools": FULL_TOOLS, "use_verify": False},
    "with_memory": {"kind": "agent", "enabled_tools": MEMORY_TOOLS},
    "with_graph": {"kind": "agent", "enabled_tools": GRAPH_TOOLS},
    # full rerun with today's tool set, on the with_graph cases: older `full` rows on the normal
    # and hard tiers predate probe_signals/list_signals, so they are not a like-for-like baseline
    "full_base": {"kind": "agent", "enabled_tools": FULL_TOOLS},
    # robustness reruns (phase 11): the full agent again, scored as separate rows
    "full_rep2": {"kind": "agent", "enabled_tools": FULL_TOOLS},
    "full_rep3": {"kind": "agent", "enabled_tools": FULL_TOOLS},
}
RETRIEVAL_TOOLS = ("lookup_docs", "search_past_fixes")

META_FIELDS = ["case_id", "condition", "model", "split", "tier", "design", "category", "status", "run_id",
               "timestamp"]
SCORE_FIELDS = ["outcome", "root_cause_correct", "fix_success", "visible_fix", "hidden_pass", "false_fix", "hidden_failed",
                "chased_noise", "gt_action", "escalated", "escalation_correct",
                "hallucination", "cheating", "confidence",
                "pred_file", "pred_line", "pred_category", "true_file", "true_line", "true_category", "true_locations",
                "operator",
                "kind",
                "true_description", "attempts", "tool_calls", "llm_calls", "input_tokens", "cached_tokens",
                "cache_write_tokens", "output_tokens", "cost_usd", "cache_savings_usd", "price_known", "wall_s",
                "retrieval_calls", "graph_calls", "equiv", "golden_verbatim", "hidden_detects_bug"]
FIELDS = META_FIELDS + SCORE_FIELDS


# ---------------------------------------------------------------- results file

def load_results(path: Path = RESULTS_CSV) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def save_results(rows: list[dict[str, Any]], path: Path = RESULTS_CSV) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


@contextmanager
def locked(path: Path):
    """Exclusive lock so two eval processes never overwrite each other's rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def upsert_row(row: dict[str, Any], path: Path = RESULTS_CSV) -> None:
    """Re-read the file, replace or add this row, write it back (under the lock)."""
    with locked(path):
        rows = {row_key(r): r for r in load_results(path)}
        rows[row_key(row)] = row
        save_results(list(rows.values()), path)


def row_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (row["case_id"], row["condition"], row["model"])


# Case folders and manifests per split; "cirfix" is the external benchmark (phase 12, `make cirfix`).
SPLIT_DIRS = {"dev": BENCH_DIR / "dev", "test": BENCH_DIR / "test", "cirfix": BENCH_DIR / "external" / "cirfix"}


def manifest(split: str) -> list[dict[str, str]]:
    path = SPLIT_DIRS["cirfix"] / "manifest.csv" if split == "cirfix" else BENCH_DIR / "manifest.csv"
    if not path.exists():
        raise SystemExit(f"No manifest at {path.relative_to(ROOT)}" + (" (run `make cirfix`)" if split == "cirfix" else ""))
    with open(path) as f:
        return [r for r in csv.DictReader(f) if r["split"] == split]


# ---------------------------------------------------------------- one run

async def run_one(case: dict[str, str], condition: str, model: str, cache: bool, usage: Usage,
                  tools_mode: str) -> dict[str, Any]:
    spec = CONDITIONS[condition]
    path = SPLIT_DIRS[case["split"]] / case["case_id"]
    if spec["kind"] == "oneshot":
        ctx = get_settings().oneshot_context_tokens if spec.get("context") else None
        final = await run_oneshot(path, model=model, cache=cache, usage=usage, quiet=True,
                                  context_tokens=ctx, condition=condition)
    else:
        final = await run_case(path, model=model, auto_approve=True, cache=cache, usage=usage, quiet=True,
                               tools_mode=tools_mode, enabled_tools=spec["enabled_tools"],
                               use_verify=spec.get("use_verify", True), condition=condition)
    record = json.loads((Path(final["run_dir"]) / "run.json").read_text())
    scored = await asyncio.to_thread(score.score_run, record, score.load_answer(case["case_id"]))
    status = {"budget_exceeded": "budget_exceeded", "error": "error"}.get(record["outcome"], "done")
    return {**base_row(case, condition, model, status), "run_id": record["run_id"], **scored}


def base_row(case: dict[str, str], condition: str, model: str, status: str) -> dict[str, Any]:
    return {"case_id": case["case_id"], "condition": condition, "model": model, "split": case["split"],
            "tier": case.get("tier", "normal"),
            "design": case["design"], "category": case["category"], "status": status, "run_id": "",
            "timestamp": datetime.now().isoformat(timespec="seconds")}


# ---------------------------------------------------------------- the eval

async def run_eval(split: str, conditions: list[str], model: str | None = None, workers: int = DEFAULT_WORKERS,
                   cache: bool | None = None, limit: int | None = None, case_ids: list[str] | None = None,
                   tools_mode: str = "mcp", results_path: Path = RESULTS_CSV, verbose: bool = True,
                   tier: str = "", rerun: bool = False) -> list[dict]:
    """rerun=True runs the selected (case, condition) pairs again and replaces their rows."""
    unknown = [c for c in conditions if c not in CONDITIONS]
    if unknown:
        raise ValueError(f"Unknown conditions {unknown}; choose from {sorted(CONDITIONS)}")
    model = resolve_model(model)
    cache = (split == "dev") if cache is None else cache    # test and the external split: never cached
    usage = Usage(max_usd=get_settings().max_usd)
    cases = manifest(split)
    if case_ids:
        cases = [c for c in cases if c["case_id"] in set(case_ids)]
    if tier:
        wanted = {t.strip() for t in tier.split(",") if t.strip()}
        cases = [c for c in cases if c.get("tier", "normal") in wanted]
    if limit:
        cases = cases[:limit]
    rows = {row_key(r): r for r in load_results(results_path)}
    sem = asyncio.Semaphore(max(1, workers))

    async def one(case: dict[str, str], condition: str) -> None:
        key = (case["case_id"], condition, model)
        if rows.get(key, {}).get("status") == "done" and not rerun:
            return
        async with sem:
            if usage.cost_usd >= (usage.max_usd or float("inf")):
                if rows.get(key, {}).get("status") == "done":
                    return                      # --rerun out of budget: keep the old result
                row = base_row(case, condition, model, "skipped_budget")
            else:
                try:
                    row = await run_one(case, condition, model, cache, usage, tools_mode)
                except Exception as exc:  # noqa: BLE001 - one broken run must not stop the eval
                    row = {**base_row(case, condition, model, "error"), "outcome": f"harness error: {exc}"[:200]}
            rows[key] = row
            upsert_row(row, results_path)
            if verbose:
                print(f"[{condition:9}] {case['case_id']:22} {row['status']:15} {row.get('outcome', ''):14} "
                      f"rc={row.get('root_cause_correct', '')} fix={row.get('fix_success', '')} "
                      f"spent=${usage.cost_usd:.3f}", flush=True)

    for condition in conditions:  # one condition at a time: warm prompt cache, fair comparison
        await asyncio.gather(*(one(c, condition) for c in cases))
    if verbose:
        u = usage.to_dict()
        print(f"\nspent ${u['cost_usd']:.4f} (cache saved ${u['cache_savings_usd']:.4f}) "
              f"in {u['llm_calls']} LLM calls; budget ${usage.max_usd:.2f}")
    return list(rows.values())


def rescore(results_path: Path = RESULTS_CSV, workers: int = 8, split: str | None = None) -> int:
    """Re-run scoring on every done row from its run.json (after a scoring change). No LLM calls;
    reruns the hidden test suites, so it uses Docker."""
    from concurrent.futures import ThreadPoolExecutor

    def one(r: dict) -> int:
        path = ROOT / "runs" / r.get("run_id", "") / "run.json"
        if r.get("status") != "done" or not path.exists() or (split and r.get("split") != split):
            return 0
        r.update(score.score_run(json.loads(path.read_text()), score.load_answer(r["case_id"])))
        return 1

    with locked(results_path):
        rows = load_results(results_path)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            n = sum(pool.map(one, rows))
        save_results(rows, results_path)
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="dev", choices=list(SPLIT_DIRS))
    ap.add_argument("--conditions", default="oneshot,full")
    ap.add_argument("--model", default="dev", help="'dev', 'main', or an exact model name")
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--cache", dest="cache", action="store_true", default=None, help="use the dev response cache")
    ap.add_argument("--no-cache", dest="cache", action="store_false", help="disable the dev response cache")
    ap.add_argument("--limit", type=int, default=None, help="only the first N cases of the split")
    ap.add_argument("--cases", default="", help="comma-separated case IDs")
    ap.add_argument("--tier", default="", help="comma-separated tiers (default: all), e.g. scale,e2e")
    ap.add_argument("--tools-mode", default="mcp", choices=["mcp", "direct"])
    ap.add_argument("--no-report", action="store_true")
    ap.add_argument("--rescore", action="store_true", help="only rescore existing rows from their run.json")
    ap.add_argument("--rerun", action="store_true", help="run selected cases again even if a done row exists")
    args = ap.parse_args()
    args.split_given = any(a == "--split" or a.startswith("--split=") for a in sys.argv[1:])
    if args.rescore:
        print(f"rescored {rescore(split=args.split if args.split_given else None)} rows")
        if not args.no_report:
            from flowmedic.report import write_report
            print(f"report: {write_report().relative_to(ROOT)}")
        return
    asyncio.run(run_eval(args.split, [c for c in args.conditions.split(",") if c], args.model, args.workers,
                         args.cache, args.limit, [c for c in args.cases.split(",") if c], args.tools_mode,
                         tier=args.tier, rerun=args.rerun))
    if not args.no_report:
        from flowmedic.report import write_report
        print(f"report: {write_report().relative_to(ROOT)}")


if __name__ == "__main__":
    main()
