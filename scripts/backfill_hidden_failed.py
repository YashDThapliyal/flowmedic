"""One-off, scoring side: fill results.csv's `hidden_failed` column (added after these rows were
scored) from each false-fix run's hidden-suite log, so the review UI can show which hidden-test
categories caught a false fix without ever opening the log. Rewrites results.csv atomically."""
import csv
from pathlib import Path

from flowmedic.config import ROOT
from flowmedic.eval import FIELDS, RESULTS_CSV
from flowmedic.score import hidden_failed


def main() -> None:
    rows = list(csv.DictReader(RESULTS_CSV.open()))
    filled = 0
    for r in rows:
        if r.get("false_fix") == "1" and r.get("hidden_pass") == "0" and not r.get("hidden_failed"):
            run_json = ROOT / "runs" / r["run_id"] / "run.json"
            workdir = f"runs/{r['run_id']}/work" if run_json.exists() else ""
            r["hidden_failed"] = hidden_failed({"workdir": workdir})
            filled += bool(r["hidden_failed"])
    tmp = RESULTS_CSV.with_suffix(".tmp")
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(RESULTS_CSV)
    print(f"filled hidden_failed for {filled} false-fix rows")


if __name__ == "__main__":
    main()
