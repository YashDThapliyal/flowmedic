"""Record demo traces from live runs.

    python -m flowmedic.demo record          # demo/demo_case.txt -> traces/demo.json (only from a fixed run)
    python -m flowmedic.demo record --fail   # demo/demo_fail_case.txt -> traces/demo_fail.json

The demo uses the main model and the full agent. The failure demo shows a real, measured
limitation: with the cheap model and the verify step turned off, the agent confidently
fixes one site of a two-site bug and stops (2 of 3 trial runs). The recorder reruns the
checks on the agent's branch and appends them to the trace, so the replay shows that the
"fix" still fails.
A trace is the run's events.jsonl; `make demo-replay` renders it with no API calls.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from flowmedic.agent.graph import FULL_TOOLS, run_case
from flowmedic.agent.nodes import compact_checks
from flowmedic.checks import run_all_checks
from flowmedic.config import ROOT, TRACES_DIR

DEMO_DIR = ROOT / "demo"
CASES = {False: (DEMO_DIR / "demo_case.txt", TRACES_DIR / "demo.json"),
         True: (DEMO_DIR / "demo_fail_case.txt", TRACES_DIR / "demo_fail.json"),
         "hard": (DEMO_DIR / "demo_hard_case.txt", TRACES_DIR / "demo_hard.json")}


def case_path(fail: bool | str = False) -> Path:
    return ROOT / CASES[fail][0].read_text().strip()


def recheck_events(workdir: str, t: float) -> tuple[list[dict], bool]:
    """Events showing an independent rerun of every check on the agent's branch."""
    result = compact_checks(run_all_checks(workdir))
    note = ("All checks pass." if result["ok"] else
            f"Still failing: {', '.join(result['failed_tests']) or 'see table'}. The confident fix was incomplete; "
            "the verify step exists to catch exactly this.")
    return [{"type": "node_start", "node": "verify", "attempt": 0, "t": t + 0.5},
            {"type": "info", "text": "Engineer reruns all checks on the unverified fix branch:", "t": t + 0.6},
            {"type": "checks", "results": result, "t": t + 2.0},
            {"type": "info", "text": note, "t": t + 2.2}], result["ok"]


async def record_hard(tries: int) -> int:
    """demo-hard: an end-to-end failure that one-shot misses; keep a fixed run that probed signals."""
    out = CASES["hard"][1]
    for attempt in range(1, tries + 1):
        final = await run_case(case_path("hard"), model="main", auto_approve=True, cache=False,
                               enabled_tools=FULL_TOOLS)
        probed = any(t["tool"] == "probe_signals" for t in final.get("tool_calls", []))
        if final.get("outcome") == "fixed" and probed:
            TRACES_DIR.mkdir(parents=True, exist_ok=True)
            out.write_text((Path(final["run_dir"]) / "events.jsonl").read_text())
            print(f"saved {out.relative_to(ROOT)} from {final['run_id']}")
            return 0
        print(f"attempt {attempt}: outcome {final.get('outcome')}, probed={probed}; retrying", file=sys.stderr)
    return 1


async def record(fail: bool, tries: int) -> int:
    out = CASES[fail][1]
    for attempt in range(1, tries + 1):
        if fail:
            final = await run_case(case_path(True), model="dev", auto_approve=True, cache=False,
                                   enabled_tools=FULL_TOOLS, use_verify=False)
        else:
            final = await run_case(case_path(False), model="main", auto_approve=True, cache=False,
                                   enabled_tools=FULL_TOOLS)
        lines = (Path(final["run_dir"]) / "events.jsonl").read_text().splitlines()
        events = [json.loads(line) for line in lines if line.strip()]
        if fail:
            extra, ok = recheck_events(final["workdir"], events[-1]["t"])
            if ok:
                print(f"attempt {attempt}: the unverified fix happened to be complete; retrying", file=sys.stderr)
                continue
            events += extra
        elif final.get("outcome") != "fixed":
            print(f"attempt {attempt}: outcome {final.get('outcome')}; retrying", file=sys.stderr)
            continue
        TRACES_DIR.mkdir(parents=True, exist_ok=True)
        out.write_text("".join(json.dumps(e) + "\n" for e in events))
        print(f"saved {out.relative_to(ROOT)} from {final['run_id']} (outcome {final.get('outcome')})")
        return 0
    print("no suitable run to record", file=sys.stderr)
    return 1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["record"])
    ap.add_argument("--fail", action="store_true", help="record the honest-failure demo instead")
    ap.add_argument("--hard", action="store_true", help="record the demo-hard trace (agent wins by probing)")
    ap.add_argument("--tries", type=int, default=3)
    args = ap.parse_args()
    sys.exit(asyncio.run(record_hard(args.tries) if args.hard else record(args.fail, args.tries)))


if __name__ == "__main__":
    main()
