"""Read-side data for the review UI: runs, cases, the queue, the review gate, and results.

Everything here is computed from run records (runs/<run_id>/run.json + events.jsonl), the bench
manifests, and results/results.csv. Two rules:
- Nothing under bench/_answers/ is ever read or served (`safe_path` refuses it; tests check).
- The hidden suite's scoring logs (runs/<id>/logs/hidden*.log) are never listed, served or read.
- results.csv also holds scoring columns derived from the hidden answers (true_file, ...). Only the
  whitelisted outcome/cost columns below are passed on; the UI shows outcome labels, never answers.
"""
from __future__ import annotations

import csv
import json
import re
import io
import shutil
import subprocess
import tarfile
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from flowmedic.config import ANSWERS_DIR, BENCH_DIR, RESULTS_DIR, ROOT, RUNS_DIR
from flowmedic.server import titles

RUN_ID = re.compile(r"^[A-Za-z0-9_.-]{1,200}$")
CASE_ID = re.compile(r"^[A-Za-z0-9_.-]{1,120}$")
AGENT_CONDITIONS = ("full", "with_graph", "with_memory", "no_retrieval", "no_verify", "full_base",
                    "full_rep2", "full_rep3", "live")
CASE_DIRS = {"dev": BENCH_DIR / "dev", "test": BENCH_DIR / "test", "cirfix": BENCH_DIR / "external" / "cirfix"}
# results.csv columns the UI may see (outcomes and costs; never the true_* answer columns)
RESULT_FIELDS = ("case_id", "condition", "model", "split", "tier", "design", "status", "run_id", "timestamp",
                 "outcome", "root_cause_correct", "fix_success", "visible_fix", "hidden_pass", "false_fix", "hidden_failed",
                 "escalated", "escalation_correct", "gt_action", "confidence", "tool_calls", "llm_calls",
                 "input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens", "cost_usd",
                 "cache_savings_usd", "wall_s", "graph_calls", "equiv", "golden_verbatim", "hidden_detects_bug")
NOT_VERIFIED = ["Timing and QoR (no STA run)", "Real-library area and power", "Gate-level simulation",
                "Formal properties", "CDC/RDC", "Other configurations and parameterizations",
                "Hidden regression suites (scored offline by the benchmark, not run here)",
                "Constructs Icarus cannot parse (outside its Verilog subset; simulated only what it accepts)"]


class Forbidden(ValueError):
    """A request tried to reach something the UI must not serve."""


def safe_path(path: Path, allowed: list[Path]) -> Path:
    """Resolve `path` and refuse anything outside `allowed` roots or inside bench/_answers/."""
    p = Path(path).resolve()
    answers = ANSWERS_DIR.resolve()
    if p == answers or answers in p.parents:
        raise Forbidden("hidden answers are never served")
    if not any(p == a.resolve() or a.resolve() in p.parents for a in allowed):
        raise Forbidden("path outside the allowed folders")
    return p


def run_dir(run_id: str) -> Path:
    if not RUN_ID.match(run_id) or run_id.startswith(("_", ".")):
        raise Forbidden("bad run id")
    return safe_path(RUNS_DIR / run_id, [RUNS_DIR])


# ---------------------------------------------------------------- indexes

def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _stamp(run_id: str) -> float:
    m = re.search(r"-(\d{8})-(\d{6})-[0-9a-f]{4}$", run_id)
    if not m:
        return 0.0
    return datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").timestamp()


@lru_cache(maxsize=4)
def _results(mtime: float) -> dict[str, dict]:
    path = RESULTS_DIR / "results.csv"
    if not path.exists():
        return {}
    with open(path) as f:
        return {r["run_id"]: {k: r.get(k, "") for k in RESULT_FIELDS} for r in csv.DictReader(f) if r.get("run_id")}


def results_by_run() -> dict[str, dict]:
    path = RESULTS_DIR / "results.csv"
    return _results(path.stat().st_mtime if path.exists() else 0.0)


def results_rows() -> list[dict]:
    return list(results_by_run().values())


@lru_cache(maxsize=4)
def _cases(mtime: float) -> dict[str, dict]:
    out: dict[str, dict] = {}
    with open(BENCH_DIR / "manifest.csv") as f:
        for r in csv.DictReader(f):     # (the manifest's category column is not passed on)
            out[r["case_id"]] = {"case_id": r["case_id"], "split": r["split"], "design": r["design"],
                                 "tier": r.get("tier", "normal")}
    ext = CASE_DIRS["cirfix"] / "manifest.csv"
    if ext.exists():
        with open(ext) as f:
            for r in csv.DictReader(f):
                out[r["case_id"]] = {"case_id": r["case_id"], "split": "cirfix", "design": r["design"], "tier": "cirfix"}
    return out


def cases() -> dict[str, dict]:
    m = BENCH_DIR / "manifest.csv"
    return _cases(m.stat().st_mtime if m.exists() else 0.0)


_RUNS: dict[str, tuple[float, dict]] = {}


def run_summaries() -> list[dict]:
    """One summary per run folder with a run.json (cached by mtime) or an in-progress events file."""
    out = []
    for d in RUNS_DIR.iterdir():
        if not d.is_dir() or d.name.startswith(("_", ".")):
            continue
        rj = d / "run.json"
        if rj.exists():
            mtime = rj.stat().st_mtime
            cached = _RUNS.get(d.name)
            if not cached or cached[0] != mtime:
                rec = _read_json(rj) or {}
                cached = (mtime, summarize(rec, d.name))
                _RUNS[d.name] = cached
            out.append(cached[1])
        elif (d / "events.jsonl").exists():
            rec = record_from_events(events_or_empty(d.name))
            out.append({**summarize(rec, d.name), "case_id": re.sub(r"-\d{8}-\d{6}-[0-9a-f]{4}$", "", d.name),
                        "condition": "live", "outcome": "running"})
    return out


def stage(checks: dict | None) -> str:
    """The first failing stage of the initial checks: flow (config), lint, sim, synth."""
    if not checks:
        return ""
    lint = checks.get("lint") or {}
    if not lint.get("ok", True) and "flow config" in lint.get("summary", ""):
        return "flow"
    for name in ("lint", "sim", "synth"):
        if not (checks.get(name) or {}).get("ok", True):
            return name
    return ""


def signature(checks: dict | None) -> str:
    """Normalized failure signature (numbers, paths, and quoted names removed) used to bin runs."""
    from flowmedic.memory import error_signature
    sig = error_signature(checks).splitlines()[:2]
    text = " | ".join(sig)
    text = re.sub(r"0x[0-9a-fA-F]+|\b\d+\b", "N", text)
    text = re.sub(r"'[^']*'|\"[^\"]*\"|\S+\.v:\S*", "_", text)
    return text[:160]


def summarize(rec: dict, run_id: str) -> dict:
    diag = rec.get("diagnosis") or {}
    verify = rec.get("verify") or []
    engineer = _read_json(RUNS_DIR / run_id / "review.json") if (RUNS_DIR / run_id / "review.json").exists() else None
    return {"run_id": run_id, "case_id": rec.get("case_id", ""), "condition": rec.get("condition", "full"),
            "model": rec.get("model", ""), "outcome": rec.get("outcome", ""), "ts": _stamp(run_id),
            "confidence": diag.get("confidence", ""), "stage": stage(rec.get("initial_checks")),
            "signature": signature(rec.get("initial_checks")), "review": rec.get("review", ""),
            "cost_usd": (rec.get("usage") or {}).get("cost_usd", 0), "wall_s": rec.get("wall_s", 0),
            "title": titles.short_title(diag, first_failure(rec.get("initial_checks")), rec.get("initial_checks")),
            "action": diag.get("action", ""), "escalation": diag.get("escalation") or "",
            "verified": bool(verify and verify[-1].get("ok")), "decision": (engineer or {}).get("decision", "")}


def live_spend() -> float:
    """Total LLM spend of the runs started from the UI (condition "live"), finished or in progress."""
    total = 0.0
    for r in run_summaries():
        if r["condition"] != "live":
            continue
        if r.get("cost_usd"):
            total += float(r["cost_usd"] or 0)
            continue
        for e in reversed(events_or_empty(r["run_id"])):      # still running: the latest running total
            if e.get("usage"):
                total += float(e["usage"].get("cost_usd") or 0)
                break
    return round(total, 6)


def events_or_empty(run_id: str) -> list[dict]:
    try:
        return events(run_id)
    except (Forbidden, OSError):
        return []


# ---------------------------------------------------------------- queue

def apply_triage(rows: list[dict], state: dict[str, dict]) -> list[dict]:
    """Owner, waiver, duplicate, comment count and hand-made bin from the triage state."""
    out = []
    for r in rows:
        t = state.get(r["case_id"]) or {}
        out.append({**r, "owner": t.get("owner") or r.get("owner", ""), "waived": t.get("waived"),
                    "duplicate_of": t.get("duplicate_of"), "comments": len(t.get("comments") or []),
                    "bin": t.get("bin") or r.get("signature") or "(no failure)"})
    return out


def regressed(row: dict, approvals: list[tuple[float, str]]) -> bool:
    """A case regressed when it failed again (its latest run started) after an engineer approved a fix
    for a different case with the same failure signature."""
    return any(case != row["case_id"] and ts < row["last_run"] for ts, case in approvals)


def queue(approved_bins: dict[str, list[tuple[float, str]]] | None = None, triage: dict[str, dict] | None = None) -> list[dict]:
    """One row per case: its latest agent run, plus NEW / KNOWN / REGRESSED from signature bins.
    NEW = first case whose failure signature lands in this bin; KNOWN = the bin already has an
    earlier case and is still open; REGRESSED = the case failed again after an engineer approved a
    fix for another case in this bin (auto-approved benchmark runs do not close a bin)."""
    approved_bins = approved_bins or {}
    runs = [r for r in run_summaries() if r["condition"] in AGENT_CONDITIONS]
    by_case: dict[str, list[dict]] = {}
    for r in runs:
        by_case.setdefault(r["case_id"], []).append(r)
    known = cases()
    rows = []
    for cid, rs in by_case.items():
        if cid not in known:          # superseded or scratch runs (e.g. test fixtures) are not queued
            continue
        rs.sort(key=lambda r: r["ts"])
        latest = rs[-1]
        info = known.get(cid, {"case_id": cid, "split": "", "design": "", "tier": ""})
        rows.append({**info, "run_id": latest["run_id"], "outcome": latest["outcome"], "model": latest["model"],
                     "condition": latest["condition"], "title": latest.get("title", ""),
                     "action": latest.get("action", ""), "escalation": latest.get("escalation", ""),
                     "verified": latest.get("verified", False), "decision": latest.get("decision", ""),
                     "confidence": latest["confidence"], "stage": latest["stage"] or rs[0]["stage"],
                     "signature": latest["signature"] or rs[0]["signature"], "first_seen": rs[0]["ts"],
                     "last_run": latest["ts"], "runs": len(rs), "owner": ""})
    rows = apply_triage(rows, triage or {})
    rows.sort(key=lambda r: r["first_seen"])
    seen_bins: set[str] = set()
    for r in rows:
        b = r["bin"]
        if r["waived"]:
            r["tag"] = "WAIVED"
        elif b not in seen_bins:
            r["tag"] = "NEW"
        elif regressed(r, approved_bins.get(b, [])):
            r["tag"] = "REGRESSED"
        else:
            r["tag"] = "KNOWN"
        seen_bins.add(b)
    order = {"REGRESSED": 0, "NEW": 1, "KNOWN": 2, "WAIVED": 3}
    rows.sort(key=lambda r: (order[r["tag"]], -r["last_run"]))
    now = time.time()
    for r in rows:
        r["age_s"] = max(0, now - r["first_seen"])
    return rows


# ---------------------------------------------------------------- one run

def events(run_id: str) -> list[dict]:
    path = run_dir(run_id) / "events.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def record(run_id: str) -> dict:
    return _read_json(run_dir(run_id) / "run.json") or {}


def git(work: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(work), *args], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise FileNotFoundError(r.stderr.strip()[:200])
    return r.stdout


def file_at(run_id: str, path: str, rev: str = "base") -> str:
    """A design file as the case was given (rev=base) or with the fix (rev=fix)."""
    d = run_dir(run_id)
    work = safe_path(d / "work", [RUNS_DIR])
    if path.startswith("/") or ".." in Path(path).parts or not path.split("/")[0] in ("rtl", "tb", "flow"):
        raise Forbidden("only rtl/, tb/ and flow/ files")
    rec = record(run_id)
    if rev == "fix":
        branch = (rec.get("verify") or [{}])[-1].get("branch") or "HEAD"
        return git(work, "show", f"{branch}:{path}")
    return git(work, "show", f"main:{path}")


SCORING_LOG = re.compile(r"^hidden")       # written by offline scoring from the hidden answers


def log_text(run_id: str, name: str) -> str:
    if not re.match(r"^[\w.-]+\.log$", name):
        raise Forbidden("bad log name")
    if SCORING_LOG.match(name):
        raise Forbidden("scoring logs are not served (they come from the hidden answers)")
    d = run_dir(run_id)
    return safe_path(d / "logs" / name, [d / "logs"]).read_text(errors="replace")


def logs(run_id: str) -> list[str]:
    d = run_dir(run_id) / "logs"
    return sorted(p.name for p in d.glob("*.log") if not SCORING_LOG.match(p.name)) if d.exists() else []


def first_failure(checks: dict | None) -> dict | None:
    """The first failing test line: name, signal, expected/observed values, cycle (for the cursor)."""
    if not checks:
        return None
    text = (checks.get("sim") or {}).get("summary", "")
    m = re.search(r"TEST (\S+) FAIL: (.*)", text)
    if not m:
        return None
    out = {"test": m.group(1), "message": m.group(2)}
    m2 = re.search(r"(\S+) expected (\S+) got (\S+) at cycle (\d+)", m.group(2))
    if m2:
        out.update(signal=m2.group(1), expected=m2.group(2), observed=m2.group(3), cycle=int(m2.group(4)))
    m3 = re.search(r"at cycle (\d+)|first at line (\d+)", m.group(2))
    if m3 and "cycle" not in out and m3.group(1):
        out["cycle"] = int(m3.group(1))
    return out


def probes(rec: dict) -> list[dict]:
    """The agent's probe_signals calls: signals and cycle windows (for the waveform strip)."""
    out = []
    for t in rec.get("tool_calls") or []:
        if t.get("tool") == "probe_signals" and t.get("ok"):
            a = t.get("args") or {}
            out.append({"signals": a.get("signals", []), "start": a.get("start_cycle"), "end": a.get("end_cycle")})
    return out


def calibration(rec: dict) -> dict | None:
    """'High: 14/16 correct on this tier': root-cause accuracy of runs with the same tier, model,
    condition and confidence word, from the scored results."""
    conf = (rec.get("diagnosis") or {}).get("confidence")
    info = cases().get(rec.get("case_id", ""), {})
    if not conf or not info:
        return None
    cond = rec.get("condition") or "full"
    cond = "full" if cond == "live" else cond      # UI-started runs are the full agent
    rows = [r for r in results_rows() if r["tier"] == info["tier"] and r["model"] == rec.get("model")
            and r["condition"] == cond and r["confidence"] == conf and r["status"] == "done"]
    if not rows:
        return {"confidence": conf, "k": 0, "n": 0, "tier": info["tier"]}
    k = sum(1 for r in rows if r["root_cause_correct"] == "1")
    return {"confidence": conf, "k": k, "n": len(rows), "tier": info["tier"]}


def _seed_note(case_path: str) -> str:
    """How the reproduction was seeded: the testbench's seed plusargs, or deterministic."""
    from flowmedic.checks import seed_plusargs
    try:
        names = seed_plusargs(ROOT / case_path) if case_path else []
    except Exception:  # noqa: BLE001 - informational only
        names = []
    return f"seed: the testbench default (vary with +{names[0]}=<n>)" if names else "seed: none (deterministic testbench)"


MODULE_DECL = re.compile(r"^\s*module\s+(\w+)", re.MULTILINE)


def modules_touched(rec: dict) -> list[str]:
    """Modules that contain the diff's changed lines, read from the case as given (git main)."""
    import subprocess
    diff, workdir = rec.get("diff") or "", rec.get("workdir") or ""
    if not diff or not workdir or not (ROOT / workdir / ".git").exists():
        return []
    mods: set[str] = set()
    for section in re.split(r"^diff --git ", diff, flags=re.MULTILINE):
        m = re.search(r"^--- a/(\S+)", section, re.MULTILINE)
        if not m:
            continue
        res = subprocess.run(["git", "-C", str(ROOT / workdir), "show", f"main:{m.group(1)}"],
                             capture_output=True, text=True, timeout=10)
        if res.returncode != 0:
            continue
        lines = res.stdout.splitlines()
        for h in re.finditer(r"^@@ -(\d+)", section, re.MULTILINE):
            upto = "\n".join(lines[: int(h.group(1)) + 3])
            decls = MODULE_DECL.findall(upto)
            if decls:
                mods.add(decls[-1])
    return sorted(mods)


def review_gate(rec: dict, live: dict | None = None) -> dict:
    """The review gate's items, each with a status (ok | pending | fail | info)."""
    init, final = rec.get("initial_checks") or {}, rec.get("final_checks") or {}
    verify = rec.get("verify") or []
    last = verify[-1] if verify else {}
    ff = first_failure(init)
    case = rec.get("case_path", "")
    items = []
    reproduced = bool(init) and not init.get("ok", True)
    items.append({"key": "repro", "label": "Reproduced" if reproduced else "Not reproduced",
                  "status": "ok" if reproduced else ("pending" if not init else "fail"),
                  "detail": f"flowmedic check {case}" + (f"  (first failure: {ff['test']})" if ff else "") + f"; {_seed_note(case)}"})
    seeds = last.get("seeds") or []
    if last.get("skipped"):
        items.append({"key": "verify", "label": "Fix not verified (verify step off)", "status": "fail", "detail": ""})
    elif not last:
        items.append({"key": "verify", "label": "Fix verification", "status": "pending", "detail": "not run yet"})
    else:
        if seeds and seeds[0].get("deterministic"):
            detail = "deterministic testbench (no seed input): 1 run covers every seed"
            label = "Fix verified (1 of 1 runs)" if last.get("ok") else "Fix failed verification"
        elif seeds:
            k = sum(s["ok"] for s in seeds)
            label = f"Fix verified on {k} of {len(seeds)} seeds" if last.get("ok") else f"Fix passes {k} of {len(seeds)} seeds"
            detail = "seeds " + ", ".join(str(s["seed"]) for s in seeds)
        else:
            label = "Fix verified (1 run; recorded before multi-seed verification)" if last.get("ok") else "Fix failed verification"
            detail = "older run: one check run, seeds not recorded"
        items.append({"key": "verify", "label": label, "status": "ok" if last.get("ok") else "fail", "detail": detail})
    before = {t for t in init.get("failed_tests", [])}
    after = {t for t in final.get("failed_tests", [])} if final else set()
    if final:
        newly_pass, newly_fail = sorted(before - after), sorted(after - before)
        items.append({"key": "regression", "label": f"Visible testbench: {len(newly_pass)} newly passing, "
                      f"{len(newly_fail)} newly failing",
                      "status": "ok" if not newly_fail and final.get("ok") else "fail",
                      "detail": "suite run: the case's visible tests only"})
    if final:
        li, lf = init.get("lint") or {}, final.get("lint") or {}
        skipped = "Skipped" in lf.get("summary", "")
        items.append({"key": "lint", "label": "Lint: not required for this design" if skipped else
                      f"Lint: {'clean' if lf.get('ok') else 'failing'} after the fix (was {'clean' if li.get('ok') else 'failing'})",
                      "status": "info" if skipped else ("ok" if lf.get("ok") else "fail"), "detail": ""})
    items.append({"key": "cells", "label": "Yosys cell-count delta (not area/timing)", "status": "info",
                  "detail": "computed on request"})
    files = sorted(set(re.findall(r"^\+\+\+ b/(\S+)", rec.get("diff") or "", re.MULTILINE)))
    added = len(re.findall(r"^\+(?!\+\+)", rec.get("diff") or "", re.MULTILINE))
    removed = len(re.findall(r"^-(?!--)", rec.get("diff") or "", re.MULTILINE))
    if files:
        mods = modules_touched(rec)
        items.append({"key": "blast", "label": f"Blast radius: {len(files)} file{'s' if len(files) != 1 else ''}, "
                      f"+{added} -{removed} lines" + (f", {len(mods)} module{'s' if len(mods) != 1 else ''}" if mods else ""),
                      "status": "info", "detail": ", ".join(files) + (f" · modules: {', '.join(mods)}" if mods else "")})
    tb_touched = bool(rec.get("cheating")) or any(f.startswith("tb/") for f in files)
    items.append({"key": "tb", "label": "Testbench untouched" if not tb_touched else "Testbench change attempted",
                  "status": "fail" if tb_touched else "ok", "detail": "patch limited to rtl/ and flow/"})
    not_verified = list(NOT_VERIFIED)
    n_seeds = len(seeds) if seeds and not seeds[0].get("deterministic") else 0
    not_verified.insert(5, f"Seeds beyond the {n_seeds} run" if n_seeds else "Other seeds (the testbench takes none)")
    ok_repro = items[0]["status"] == "ok"
    ok_verify = any(i["key"] == "verify" and i["status"] == "ok" for i in items)
    awaiting = bool(live and live.get("awaiting_review"))
    reason = ("Replays and finished runs cannot be approved" if not awaiting else
              "Unlocks when the failure is reproduced" if not ok_repro else
              "Unlocks when verification passes" if not ok_verify else "")
    return {"items": items, "not_verified": not_verified, "can_approve": awaiting and ok_repro and ok_verify,
            "approve_reason": reason}


def record_from_events(ev: list[dict]) -> dict:
    """A partial run record for a run still in progress (run.json is written when it ends)."""
    rec: dict[str, Any] = {"tool_calls": [], "verify": []}
    pending: dict | None = None
    for e in ev:
        t = e.get("type")
        if e.get("usage"):                       # running totals while live; the done event's are final
            rec["usage"] = e["usage"]
        if t == "run_start":
            rec.update(case_id=e.get("case_id"), model=e.get("model"), condition="live",
                       settings={"max_steps": e.get("max_steps")} if e.get("max_steps") else None)
        elif t == "versions":
            rec["versions"] = e.get("versions")
        elif t == "checks":
            rec["initial_checks"] = e.get("results")
        elif t == "plan":
            rec["plan"] = e.get("text")
        elif t == "tool_call":
            pending = {"tool": e.get("tool"), "args": e.get("args") or {}, "step": e.get("step")}
            rec["tool_calls"].append(pending)
        elif t == "tool_result" and pending is not None:
            pending.update(ok=e.get("ok"), summary=e.get("summary", ""))
            pending = None
        elif t == "diagnosis":
            rec["diagnosis"] = e.get("diagnosis")
        elif t == "diff":
            rec["diff"] = e.get("diff")
        elif t == "verify":
            rec["verify"].append({"ok": e.get("ok"), "branch": e.get("branch"), "seeds": e.get("seeds") or [],
                                  "skipped": e.get("skipped", False)})
            rec["final_checks"] = e.get("results")
        elif t == "done":
            rec.update(outcome=e.get("outcome"), reason=e.get("reason"), usage=e.get("usage"), wall_s=e.get("wall_s"))
    rec["wall_s"] = rec.get("wall_s") or (ev[-1].get("t", 0) if ev else 0)
    return rec


def case_tests(case_path: str) -> list[str]:
    """The visible test names a case's design.yaml declares (the case folder, never the answers)."""
    import yaml
    if not case_path:
        return []
    try:
        path = safe_path(ROOT / case_path / "design.yaml", list(CASE_DIRS.values()))
        return [str(t) for t in (yaml.safe_load(path.read_text()) or {}).get("tests") or []]
    except (Forbidden, OSError, yaml.YAMLError):
        return []


def run_view(run_id: str, live: dict | None = None) -> dict:
    """Everything the case view needs for one run (no answers)."""
    ev = events(run_id)
    rec = record(run_id) or record_from_events(ev)
    if not rec.get("case_path") and rec.get("case_id") in cases():
        info = cases()[rec["case_id"]]
        rec["case_path"] = str(CASE_DIRS[info["split"]].relative_to(ROOT) / rec["case_id"])
    case_id = rec.get("case_id") or (ev[0].get("case_id") if ev else "")
    scored = results_by_run().get(run_id)
    review_file = run_dir(run_id) / "review.json"
    engineer = _read_json(review_file) if review_file.exists() else None
    diag = rec.get("diagnosis") or {}
    return {"run_id": run_id, "case": cases().get(case_id, {"case_id": case_id}), "record": {
                k: rec.get(k) for k in ("case_id", "case_path", "condition", "model", "reasoning_effort", "plan",
                                        "tool_calls", "diagnosis", "diff", "patch_error", "cheating", "review",
                                        "verify", "attempts", "outcome", "reason", "usage", "wall_s",
                                        "initial_checks", "final_checks", "versions", "review_after_verify",
                                        "settings")},
            "events": ev, "live": bool(live), "first_failure": first_failure(rec.get("initial_checks")),
            "probes": probes(rec), "calibration": calibration(rec), "gate": review_gate(rec, live),
            "scored": scored, "engineer": engineer, "logs": logs(run_id),
            "replay_recorded": datetime.fromtimestamp(_stamp(run_id)).isoformat(timespec="minutes") if _stamp(run_id) else "",
            "tests": case_tests(rec.get("case_path", "")),
            "escalated": rec.get("outcome") == "escalated" or (engineer or {}).get("decision") == "escalate",
            "escalation": diag.get("escalation")}


def fix_ref(run_id: str) -> str:
    """The git ref holding the run's fix: its verified commit, else its fix branch."""
    rec = record(run_id) or record_from_events(events(run_id))
    last = (rec.get("verify") or [{}])[-1] or {}
    ref = last.get("commit") or last.get("branch") or ""
    if not ref:
        raise FileNotFoundError("this run has no fix to simulate")
    return ref


def base_copy(run_id: str) -> Path:
    """The case as it was given (git main of the run's work copy), extracted once for probing."""
    return _archive(run_id, "main", "ui_base")


def fix_copy(run_id: str) -> Path:
    """The case with the fix applied (its fix commit), extracted once for the "With Fix" waveform."""
    return _archive(run_id, fix_ref(run_id), "ui_fix")


def _archive(run_id: str, ref: str, folder: str) -> Path:
    d = run_dir(run_id)
    dest = d / folder
    if not (dest / "design.yaml").exists():
        if not re.fullmatch(r"[\w./-]+", ref) or ref.startswith("-"):
            raise Forbidden("bad git ref")
        blob = subprocess.run(["git", "-C", str(d / "work"), "archive", ref], capture_output=True, timeout=60)
        if blob.returncode != 0:
            raise FileNotFoundError("no working copy for this run")
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir()
        with tarfile.open(fileobj=io.BytesIO(blob.stdout)) as tf:
            tf.extractall(dest, filter="data")
    return dest
