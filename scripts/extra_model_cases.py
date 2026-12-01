"""Case IDs for the optional extra models in phase 10 (Claude via the Anthropic API, one open-weight
model via OpenRouter): a fixed stratified test subset, so their points are compared with the main
models on exactly the same cases.

    8 cases each from the normal, hard, scale and e2e tiers (picked by sha256 of the case ID, so the
    choice is fixed and not hand-picked), plus every flow (6) and escalation (9) test case = 47.

    python scripts/extra_model_cases.py      # prints comma-separated case IDs
"""
import csv
import hashlib
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[1] / "bench" / "manifest.csv"
PER_TIER = {"normal": 8, "hard": 8, "scale": 8, "e2e": 8, "flow": 99, "escalation": 99}


def extra_cases() -> list[str]:
    rows = [r for r in csv.DictReader(MANIFEST.open()) if r["split"] == "test" and r["tier"] in PER_TIER]
    out = []
    for tier, k in PER_TIER.items():
        ids = sorted((r["case_id"] for r in rows if r["tier"] == tier),
                     key=lambda c: hashlib.sha256(c.encode()).hexdigest())
        out += ids[:k]
    return sorted(out)


if __name__ == "__main__":
    print(",".join(extra_cases()))
