"""Replay mode: recorded traces render offline (no API key, no Docker) with the live renderer."""
import io
import json
import subprocess
import sys

import pytest
from rich.console import Console

from flowmedic.config import ROOT
from flowmedic.replay import load_trace, replay


def test_demo_trace_replays_offline():
    out = io.StringIO()
    done = replay(ROOT / "traces/demo.json", speed=0, console=Console(file=out, width=120))
    text = out.getvalue()
    assert done["outcome"] == "fixed"
    for part in ("Run checks", "Investigate", "diagnosis", "Approve this fix?", "all checks pass"):
        assert part in text


def test_fail_trace_shows_the_incomplete_fix():
    out = io.StringIO()
    done = replay(ROOT / "traces/demo_fail.json", speed=0, console=Console(file=out, width=120))
    text = out.getvalue()
    assert done["outcome"] == "unverified"
    assert "Still failing" in text


def test_traces_contain_no_ground_truth():
    for name in ("demo.json", "demo_fail.json", "demo_hard.json"):
        text = (ROOT / "traces" / name).read_text()
        assert "_answers" not in text and "ground_truth" not in text and "true_line" not in text


def test_load_trace_accepts_jsonl_and_list(tmp_path):
    events = [{"type": "info", "text": "hi", "t": 0}, {"type": "done", "outcome": "fixed", "t": 1}]
    a, b = tmp_path / "a.jsonl", tmp_path / "b.json"
    a.write_text("\n".join(json.dumps(e) for e in events))
    b.write_text(json.dumps(events))
    assert load_trace(a) == load_trace(b) == events
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"no_type": 1}]))
    with pytest.raises(ValueError):
        load_trace(bad)


def test_cli_replay_needs_no_api_key_or_docker(tmp_path):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "OPENAI_API_KEY": "",
           "DOCKER_HOST": "unix:///nonexistent.sock", "COLUMNS": "100"}
    r = subprocess.run([sys.executable, "-m", "flowmedic.cli", "debug", "bench/dev/stopwatch_bug_108",
                        "--replay", "traces/demo.json", "--speed", "0"], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert "replayed traces/demo.json" in r.stdout
    missing = subprocess.run([sys.executable, "-m", "flowmedic.cli", "debug", "x", "--replay", "nope.json"],
                             cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert missing.returncode == 2


def test_demo_hard_trace_shows_probing():
    out = io.StringIO()
    done = replay(ROOT / "traces/demo_hard.json", speed=0, console=Console(file=out, width=140))
    text = out.getvalue()
    assert done["outcome"] == "fixed" and "probe_signals" in text and "picorv32.v" in text
