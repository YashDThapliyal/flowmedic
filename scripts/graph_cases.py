"""Case IDs for the with_graph eval (phase 9): all scale, e2e and hard cases of a split, plus a
stratified normal-tier sample (the first case ID of each design x category bucket).

Phase 10 later added test cases (IDs _bug_501+ for scale/e2e, _bug_121+ for hard); they are left
out, so this still gives the 52 test / 39 dev cases the phase 9 eval ran (also saved in
results/graph_cases_test.txt).

    python scripts/graph_cases.py test      # prints comma-separated case IDs
"""
import csv
import sys
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[1] / "bench" / "manifest.csv"
FULL_TIERS = ("scale", "e2e", "hard")


def is_phase10(row: dict) -> bool:
    num = int(row["case_id"].rsplit("_bug_", 1)[1])
    return (row["tier"] in ("scale", "e2e") and num >= 501) or (row["tier"] == "hard" and num >= 121)


def graph_cases(split: str) -> list[str]:
    rows = [r for r in csv.DictReader(MANIFEST.open()) if r["split"] == split and not is_phase10(r)]
    picked = [r["case_id"] for r in rows if r["tier"] in FULL_TIERS]
    buckets: dict[tuple[str, str], str] = {}
    for r in sorted((r for r in rows if r["tier"] == "normal"), key=lambda r: r["case_id"]):
        buckets.setdefault((r["design"], r["category"]), r["case_id"])
    return sorted(picked + list(buckets.values()))


if __name__ == "__main__":
    print(",".join(graph_cases(sys.argv[1] if len(sys.argv) > 1 else "test")))
