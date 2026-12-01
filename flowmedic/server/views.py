"""13D views: the design-graph cone of a run, one-shot vs agent comparison, and the benchmark
explorer. Outcome labels only: nothing here reads bench/_answers/ or passes on answer columns."""
from __future__ import annotations

import re
from collections import deque
from pathlib import Path
from typing import Any

from flowmedic.compare import BIG, CHEAP
from flowmedic.server import data, titles

HUB_NAME = re.compile(r"(clk|clock|rst|reset|rst_?n|resetn|reset_?n)(_\w+)?")
HUB_FANOUT = 24
MAX_NODES = 12          # a readable local cone at 100% zoom, not the whole design
# explorer columns: (key, label, model, condition)
COLUMNS = [("big_oneshot", "Big one-shot", BIG, "oneshot"), ("big_agent", "Big agent", BIG, "full"),
           ("cheap_oneshot", "Cheap one-shot", CHEAP, "oneshot"), ("cheap_agent", "Cheap agent", CHEAP, "full"),
           ("big_ctx", "Big one-shot, 24k", BIG, "oneshot_ctx"), ("cheap_ctx", "Cheap one-shot, 24k", CHEAP, "oneshot_ctx"),
           ("big_graph", "Big agent + graph", BIG, "with_graph"), ("big_memory", "Big agent + memory", BIG, "with_memory")]


# ---------------------------------------------------------------- graph cone

def graph_cone(run_id: str, workdir: Path, k: int = 2) -> dict:
    """Signals within k hops of what the agent queried or probed, plus the root-cause signal
    (the one driven at the diagnosis's file:line), and the agent's investigation path."""
    from flowmedic import design_graph as dg
    try:
        graph = dg.load_graph(workdir, "networkx")
    except dg.GraphUnavailable as exc:
        return {"available": False, "reason": str(exc)}
    rec = data.record(run_id) or data.record_from_events(data.events(run_id))
    path: list[dict] = []
    for t in rec.get("tool_calls") or []:
        a = t.get("args") or {}
        names = [a.get("signal")] if t.get("tool") == "query_design_graph" else (
            a.get("signals") or [] if t.get("tool") == "probe_signals" else [])
        for n in names:
            try:
                path.append({"id": graph.resolve(str(n)), "tool": t.get("tool"), "step": t.get("step")})
            except KeyError:
                continue
    diag = rec.get("diagnosis") or {}
    root = None
    if diag.get("file") and diag.get("line"):
        want = {f"{diag['file']}:{diag['line'] + d}" for d in (0, -1, 1)}
        for name in graph.names():
            for e in graph.out_edges(name):
                if any(c.split("@")[1] in want for c in e.cells if "@" in c):
                    root = e.target
                    break
            if root:
                break
        if not root:
            root = next((n for n in graph.names() if (graph.info(n).src or "") in want), None)
        if not root:      # e.g. an assignment inside a case statement: name the signal assigned on that line
            try:
                line = (workdir / diag["file"]).read_text(errors="replace").splitlines()[int(diag["line"]) - 1]
            except (OSError, IndexError, ValueError):
                line = ""
            m = re.search(r"([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*<?=(?!=)", line.split("//")[0])
            if m:
                leaf = m.group(1)
                root = next((n for n in graph.names() if n.split(".")[-1] == leaf
                             and (graph.info(n).src or "").startswith(diag["file"] + ":")), None)
    seeds = list(dict.fromkeys([p["id"] for p in path] + ([root] if root else [])))
    if not seeds:
        return {"available": True, "nodes": [], "edges": [], "path": [], "root": None, "groups": {},
                "reason": "The agent did not query the graph or probe signals, and no root-cause signal was found."}
    def hub(n: str) -> bool:
        """Clock/reset nets and very-high-fanout signals connect everything, so they explain nothing."""
        leaf = n.split(".")[-1].lower()
        return bool(HUB_NAME.fullmatch(leaf)) or len(graph.out_edges(n)) > HUB_FANOUT

    def neighbors(n: str) -> list[str]:
        if hub(n):
            return []
        return [o for o in [e.driver for e in graph.in_edges(n)] + [e.target for e in graph.out_edges(n)] if not hub(o)]

    def chain(a: str, b: str, limit: int = 8) -> list[str]:
        """Shortest driver/fanout chain between two signals (undirected), or [] if far apart."""
        prev, frontier, seen = {a: None}, [a], {a}
        for _ in range(limit):
            nxt = []
            for cur in frontier:
                for o in neighbors(cur):
                    if o not in seen:
                        seen.add(o)
                        prev[o] = cur
                        if o == b:
                            out, x = [], b
                            while x is not None:
                                out.append(x)
                                x = prev[x]
                            return out[::-1]
                        nxt.append(o)
            frontier = nxt
        return []

    dist = {s_: 0 for s_ in seeds}
    path_edges: set[tuple[str, str]] = set()
    if root:                       # the story: the shortest chain from a looked-at signal to the root cause
        chains = [c for c in (chain(s_, root) for s_ in seeds if s_ != root) if c]
        if chains:
            links = min(chains, key=len)
            for n in links:
                dist.setdefault(n, 1)
            path_edges.update(zip(links, links[1:]))
    queue = deque(seeds)
    while queue and len(dist) < MAX_NODES:
        cur = queue.popleft()
        if dist[cur] >= k:
            continue
        for other in neighbors(cur):
            if other not in dist and len(dist) < MAX_NODES:
                dist[other] = dist[cur] + 1
                queue.append(other)
    ids = set(dist)
    edges, seen = [], set()
    for n in ids:
        for e in graph.out_edges(n):
            if e.target in ids and (e.driver, e.target) not in seen and e.driver != e.target:
                seen.add((e.driver, e.target))
                edges.append({"source": e.driver, "target": e.target,
                              "src": next((c.split("@")[1] for c in e.cells if "@" in c and c.split("@")[1]), "")})
    order = {p["id"]: i + 1 for i, p in reversed(list(enumerate(path)))}
    nodes = []
    for n in ids:
        info = graph.info(n)
        nodes.append({"id": n, "label": n.split(".", 1)[1] if "." in n else n, "short": n.split(".")[-1],
                      "width": info.width, "kind": info.kind, "module": info.module, "instance": info.instance,
                      "src": info.src, "distance": dist[n], "path_index": order.get(n), "root": n == root})
    groups = {nd["instance"]: nd["module"] for nd in nodes}
    return {"available": True, "nodes": nodes, "edges": edges, "path": [p["id"] for p in path], "root": root,
            "groups": groups, "k": k, "truncated": len(dist) >= MAX_NODES,
            "path_edges": [[a, b] for a, b in sorted(path_edges) if a in ids and b in ids]}


# ---------------------------------------------------------------- outcome labels

def outcome_label(row: dict) -> str:
    """fixed | false fix | root cause only | escalated correctly | missed escalation | failed."""
    if row.get("status") != "done":
        return "not run"
    if row.get("gt_action") == "escalate":
        return "escalated correctly" if row.get("escalation_correct") == "1" else "missed escalation"
    if row.get("fix_success") == "1":
        return "fixed"
    if row.get("false_fix") == "1":
        return "false fix"
    if row.get("root_cause_correct") == "1":
        return "root cause only"
    return "failed"


def explorer() -> dict:
    """Matrix of cases x conditions (test split and CirFix), latest run per cell."""
    cases = data.cases()
    cells: dict[str, dict[str, dict]] = {}
    meta: dict[str, dict] = {}       # tier/design from results.csv, for cases not on disk (CirFix before `make cirfix`)
    for r in data.results_rows():
        if r.get("split") not in ("test", "cirfix"):
            continue
        meta.setdefault(r["case_id"], {"tier": r.get("tier") or r.get("split"), "design": r.get("design", "")})
        key = next((c[0] for c in COLUMNS if c[2] == r["model"] and c[3] == r["condition"]), None)
        if not key:
            continue
        prev = cells.setdefault(r["case_id"], {}).get(key)
        if prev and prev.get("timestamp", "") > r.get("timestamp", ""):
            continue
        cells[r["case_id"]][key] = {"label": outcome_label(r), "run_id": r["run_id"], "timestamp": r.get("timestamp", "")}
    rows = []
    for cid, c in cells.items():
        info = cases.get(cid) or meta.get(cid)
        if not info:
            continue
        rows.append({"case_id": cid, "tier": info["tier"], "design": info["design"],
                     "cells": {k: {"label": v["label"], "run_id": v["run_id"]} for k, v in c.items()}})
    tier_order = ["normal", "hard", "scale", "e2e", "flow", "escalation", "noisy", "cirfix"]
    rows.sort(key=lambda r: (tier_order.index(r["tier"]) if r["tier"] in tier_order else 99, r["design"], r["case_id"]))
    present = {k for r in rows for k in r["cells"]}
    return {"columns": [{"key": k, "label": lab} for k, lab, _, _ in COLUMNS if k in present], "rows": rows}


# ---------------------------------------------------------------- compare

def _side(run_id: str) -> dict:
    rec = data.record(run_id)
    ev = data.events(run_id)
    scored = data.results_by_run().get(run_id) or {}
    ctx = next((e for e in ev if e.get("type") == "context"), None)
    if ctx is None and str(rec.get("condition", "")).startswith("oneshot"):
        try:      # older runs: recompute the (deterministic) file selection from the case and budget
            from flowmedic.baseline import oneshot_context
            budget = 24000 if rec.get("condition") == "oneshot_ctx" else None
            ctx = {**oneshot_context(data.base_copy(run_id), rec.get("initial_checks") or {}, budget), "recorded": False}
        except Exception:  # noqa: BLE001 - shown as unknown
            ctx = None
    usage = rec.get("usage") or {}
    return {"run_id": run_id, "condition": rec.get("condition"), "model": rec.get("model"),
            "diagnosis": rec.get("diagnosis"), "diff": rec.get("diff"), "outcome": rec.get("outcome"),
            "reason": rec.get("reason"), "label": outcome_label(scored) if scored else None,
            "visible_fix": scored.get("visible_fix"), "hidden_pass": scored.get("hidden_pass"),
            "tokens_in": usage.get("input_tokens"), "tokens_out": usage.get("output_tokens"),
            "cached": usage.get("cached_tokens"), "cost_usd": usage.get("cost_usd"), "wall_s": rec.get("wall_s"),
            "context": ({"files": ctx.get("files"), "left_out": ctx.get("left_out"), "budget_tokens": ctx.get("budget_tokens"),
                         "recorded": ctx.get("recorded", True)} if ctx else None),
            "steps": [{"tool": t.get("tool"), "summary": t.get("summary", ""), "args": t.get("args")}
                      for t in rec.get("tool_calls") or []]}


def compare(case_id: str, model: str | None = None) -> dict:
    """The newest one-shot (whole design and 24k-context) and agent run for a case and model."""
    model = model or BIG
    runs = [r for r in data.run_summaries() if r["case_id"] == case_id and r["model"] == model]
    pick = {}
    scored = data.results_by_run()
    for cond in ("oneshot", "oneshot_ctx", "full"):
        cand = sorted((r for r in runs if r["condition"] == cond), key=lambda r: (r["run_id"] in scored, r["ts"]))
        if cand:      # prefer the newest scored run (benchmark rows), else the newest run
            pick[cond] = _side(cand[-1]["run_id"])
    models = sorted({r["model"] for r in data.run_summaries() if r["case_id"] == case_id and r["model"]})
    return {"case_id": case_id, "model": model, "models": models, "sides": pick,
            "case": data.cases().get(case_id, {"case_id": case_id})}


# ---------------------------------------------------------------- false-fix view

PUBLIC_SCORE = ("visible_fix", "hidden_pass", "false_fix", "hidden_failed")


def public_score(scored: dict | None) -> dict | None:
    """What the UI may see of a scored row: the outcome label and fix flags. Never the answer-
    derived fields (gt_action, root-cause verdicts against the hidden answer)."""
    if not scored:
        return None
    return {"label": outcome_label(scored), **{k: scored.get(k, "") for k in PUBLIC_SCORE}}


def false_fix_view(rec: dict, scored: dict | None) -> dict | None:
    """For a scored false fix: the hidden-test categories that caught it (recorded by scoring in
    results.csv; the hidden suite's log is never opened here) and the visible tests it passed."""
    if not scored or scored.get("false_fix") != "1":
        return None
    before = set(((rec.get("initial_checks") or {}).get("failed_tests")) or [])
    after = set(((rec.get("final_checks") or {}).get("failed_tests")) or [])
    return {"hidden_failed": [c for c in (scored.get("hidden_failed") or "").split(",") if c],
            "visible_passed": sorted(before - after), "escalation_case": scored.get("gt_action") == "escalate"}


# ---------------------------------------------------------------- what the agent consulted

DOC_HEAD = re.compile(r"^\[(\S+) #\d+ score=([0-9.]+)\]\s*$", re.M)
CASE_ID = re.compile(r"\b([a-z0-9_]+_bug_\d+)\b")


def _passages(excerpt: str) -> list[dict]:
    """Split a retrieval tool's output into (title, score, first plain line) passages."""
    heads = list(DOC_HEAD.finditer(excerpt or ""))
    out = []
    for i, m in enumerate(heads):
        body = excerpt[m.end(): heads[i + 1].start() if i + 1 < len(heads) else len(excerpt)]
        line = next((ln.strip() for ln in body.splitlines() if ln.strip() and not ln.startswith("#")), "")
        out.append({"title": m.group(1), "score": float(m.group(2)), "snippet": line[:160]})
    return out


def consulted_items(events: list[dict], diagnosis: dict | None) -> dict:
    """Docs retrieved, past fixes recalled and graph queries made, each marked `cited` when the
    diagnosis mentions it."""
    diag = diagnosis or {}
    cited_text = " ".join([str(diag.get("root_cause", "")), *map(str, diag.get("evidence") or [])]).lower()
    docs: dict[str, dict] = {}
    fixes: dict[str, dict] = {}
    graph: list[dict] = []
    pending: dict | None = None
    for e in events:
        if e.get("type") == "tool_call":
            pending = e
            continue
        if e.get("type") != "tool_result" or not pending:
            continue
        tool, args = e.get("tool"), pending.get("args") or {}
        pending = None
        if tool == "lookup_docs":
            found = _passages(e.get("excerpt", ""))
            if not found:   # older runs keep only the summary: titles in parentheses
                m = re.search(r"\(([^)]*)\)", e.get("summary", ""))
                found = [{"title": t.strip(), "score": None, "snippet": ""} for t in (m.group(1).split(",") if m else []) if t.strip()]
            for d in found:
                stem = d["title"].rsplit(".", 1)[0].lower()
                docs.setdefault(d["title"], {**d, "query": args.get("query", ""),
                                             "cited": d["title"].lower() in cited_text or stem in cited_text})
        elif tool == "search_past_fixes":
            text = e.get("excerpt", "") or e.get("summary", "")
            for cid in dict.fromkeys(CASE_ID.findall(text)):
                fixes.setdefault(cid, {"case_id": cid, "cited": cid in cited_text})
            if not CASE_ID.search(text):
                fixes.setdefault(f"_{len(fixes)}", {"case_id": None, "summary": e.get("summary", ""), "cited": False})
        elif tool == "query_design_graph":
            sig = str(args.get("signal", ""))
            graph.append({"kind": args.get("kind", ""), "signal": sig, "summary": e.get("summary", ""),
                          "cited": bool(sig) and sig.split(".")[-1].lower() in cited_text})
    return {"docs": list(docs.values()), "past_fixes": list(fixes.values()), "graph": graph}


# ---------------------------------------------------------------- signature bins (13B)

def bins(rows: list[dict]) -> list[dict]:
    """Queue rows grouped by bin, with size and purity signals: how many of the members share the
    most common failing stage and agent outcome, and how many designs the bin spans."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r["bin"], []).append(r)
    out = []
    for name, members in groups.items():
        def share(key: str) -> tuple[str, float]:
            vals = [m.get(key) or "" for m in members]
            top = max(set(vals), key=vals.count)
            return top, vals.count(top) / len(vals)
        stage, stage_share = share("stage")
        outcome, outcome_share = share("outcome")
        out.append({"bin": name, "size": len(members), "stage": stage, "stage_share": round(stage_share, 2),
                    "outcome": outcome, "outcome_share": round(outcome_share, 2),
                    "designs": sorted({m.get("design", "") for m in members}),
                    "manual": any(m["bin"] != (m.get("signature") or "(no failure)") for m in members),
                    "members": [{k: m.get(k) for k in ("case_id", "run_id", "design", "stage", "outcome", "tag", "owner")}
                                for m in members]})
    out.sort(key=lambda b: (-b["size"], b["bin"]))
    return out


# ---------------------------------------------------------------- per-case tools (13B)

def blame(run_id: str, rec: dict, case: dict, span: int = 2) -> dict:
    """Suspect lines: `git blame` on the cited lines of the design's source in this repository
    (the case's own copy has a single synthetic commit, so the design history is what matters)."""
    import subprocess

    from flowmedic.config import ROOT
    diag = rec.get("diagnosis") or {}
    file, line = diag.get("file") or "", diag.get("line")
    if not file or not line or ".." in file or file.startswith("/") or not re.match(r"^[\w./-]+$", file):
        return {"available": False, "reason": "No cited line in a design source file."}
    src = ROOT / "designs" / str(case.get("design") or "") / file
    if not src.is_file():
        return {"available": False, "reason": "No cited line in a design source file."}
    n = len(src.read_text(errors="replace").splitlines())
    lo, hi = max(1, int(line) - span), min(n, int(line) + span)
    res = subprocess.run(["git", "blame", "--porcelain", "-L", f"{lo},{hi}", "--", str(src.relative_to(ROOT))],
                         cwd=ROOT, capture_output=True, text=True, timeout=20)
    if res.returncode != 0:
        return {"available": False, "reason": "git blame failed (is this a Git checkout?)"}
    lines, meta, cur = [], {}, None
    for raw in res.stdout.splitlines():
        head = re.match(r"^([0-9a-f]{40}) \d+ (\d+)", raw)
        if head:
            cur = {"commit": head.group(1)[:8], "line": int(head.group(2))}
            meta.setdefault(head.group(1)[:8], {})
        elif raw.startswith("author ") and cur:
            meta[cur["commit"]]["author"] = raw[7:]
        elif raw.startswith("author-time ") and cur:
            meta[cur["commit"]]["time"] = int(raw[12:])
        elif raw.startswith("summary ") and cur:
            meta[cur["commit"]]["summary"] = raw[8:]
        elif raw.startswith("\t") and cur:
            lines.append({**cur, **meta.get(cur["commit"], {}), "text": raw[1:], "cited": cur["line"] == int(line)})
    return {"available": True, "file": f"designs/{case.get('design')}/{file}", "lines": lines,
            "note": "Blame of the design as committed in this repository; the case's copy has the injected bug."}


def export_bundle(run_id: str, view: dict) -> bytes:
    """A zip of the run's own evidence: logs (never scoring logs), diagnosis JSON, the diff, and the
    probed waveform windows as CSV."""
    import io
    import json as _json
    import zipfile
    buf = io.BytesIO()
    rec = view["record"]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("diagnosis.json", _json.dumps(rec.get("diagnosis") or {}, indent=2))
        z.writestr("fix.diff", rec.get("diff") or "")
        z.writestr("README.txt", f"FlowMedic run {run_id} ({view['case'].get('case_id')}).\n"
                   "logs/: the run's own check logs. diagnosis.json, fix.diff: the agent's output.\n"
                   "waveform_*.csv: the agent's probed windows (cycle, then one column per signal).\n")
        for name in data.logs(run_id):          # scoring logs are already excluded
            z.writestr(f"logs/{name}", data.log_text(run_id, name))
        for i, p in enumerate(view.get("probes") or []):
            try:
                from flowmedic.probe import probe_values
                v = probe_values(data.base_copy(run_id), p["signals"][:8], p["start"], p["end"])
            except Exception:  # noqa: BLE001 - the CSV is best effort (needs Docker)
                continue
            rows = ["cycle," + ",".join(v["short"])] + [f"{c}," + ",".join(vals) for c, vals in v["rows"]]
            z.writestr(f"waveform_{i + 1}.csv", "\n".join(rows) + "\n")
    return buf.getvalue()


# ---------------------------------------------------------------- where an observed value appeared

ORIGIN_WINDOW = 4000      # cycles per re-simulated window (the probe's maximum)
ORIGIN_SPAN = 20000       # never scan back further than this


def _as_int(v: str) -> int | None:
    try:
        return int(v, 16)
    except ValueError:            # x / z
        return None


def value_origin(run_id: str, signal: str, value: str, before: int) -> dict:
    """The last cycle at or before `before` where `signal` changed to `value` (decimal, as tests
    report it). Testbenches that capture outputs and check them at the end report the check's cycle;
    this finds when the wrong value was actually produced. Scans back in re-simulated windows."""
    from flowmedic.probe import ProbeError, probe_values
    try:
        want = int(value, 0) & 0xFFFFFFFFFFFFFFFF
    except ValueError:
        return {"found": False, "reason": "the observed value is not a number"}
    base = data.base_copy(run_id)
    end = max(0, int(before))
    while end >= 0 and before - end <= ORIGIN_SPAN:
        start = max(0, end - ORIGIN_WINDOW + 1)
        try:
            v = probe_values(base, [signal], start, end)
        except ProbeError as exc:
            return {"found": False, "reason": str(exc)}
        hits = [c for c, vals in v["rows"] if _as_int(vals[0]) == want]
        if hits:
            return {"found": True, "cycle": hits[-1], "signal": v["short"][0]}
        if start == 0:
            break
        end = start - 1
    return {"found": False, "reason": f"{signal} never held {value} in the {ORIGIN_SPAN} cycles before cycle {before}"}


# ---------------------------------------------------------------- evidence (V3 selection model)

_REF = re.compile(r"((?:rtl|tb|flow)/[\w./-]+\.\w+)(?::(\d+)|,? lines? (\d+))?")
_LINE_ONLY = re.compile(r"\blines? (\d+)")
_CYCLE = re.compile(r"\bcycle (\d+)")
_TICKED = re.compile(r"`([A-Za-z_][\w.\[\]:]*)`")
CATEGORY_LABEL = {"logic": "Logic error", "lint": "Lint error", "synth": "Synthesis error", "flow": "Flow configuration"}


def _log_line(run_id: str, logs: list[str], pattern: str) -> tuple[str, int] | None:
    """The first scored-safe log (never hidden*) and 1-based line that contains `pattern`."""
    for name in logs:
        try:
            for i, line in enumerate(data.log_text(run_id, name).splitlines(), 1):
                if pattern in line:
                    return name, i
        except (data.Forbidden, OSError):
            continue
    return None


def _classify(text: str, diag_file: str) -> dict:
    """Kind and references of one evidence sentence: source (file:line), waveform (signal + cycle),
    log (a test or tool message), or fact (a statement with no reference, e.g. a spec)."""
    item: dict[str, Any] = {"text": text}
    ref = _REF.search(text)
    if ref:
        item["file"] = ref.group(1)
        line = ref.group(2) or ref.group(3)
        if line:
            item["line"] = int(line)
    elif diag_file and (m := _LINE_ONLY.search(text)):
        item["file"], item["line"] = diag_file, int(m.group(1))
    cyc = _CYCLE.search(text)
    sigs = [s for s in _TICKED.findall(text) if "/" not in s and not s.endswith((".v", ".sv"))]
    if cyc:
        item["cycle"] = int(cyc.group(1))
    if sigs:
        item["signal"] = sigs[0]
    if re.search(r"\bTEST \S+ (FAIL|PASS)|%(Warning|Error)|\bYosys\b|\blog\b", text):
        item["kind"] = "log"
    elif item.get("file") and "line" in item:
        item["kind"] = "source"
    elif cyc:
        item["kind"] = "waveform"
    else:
        item["kind"] = "fact"
    return item


def evidence(run_id: str, view: dict) -> dict:
    """Numbered evidence for the case views. The same number means the same evidence in every view
    (list, waveform, source gutter, driver path, diff). Built only from the run record, its visible
    logs and the agent's diagnosis; nothing from hidden answers or scoring logs."""
    rec = view.get("record") or {}
    diag = rec.get("diagnosis") or {}
    ff = view.get("first_failure") or {}
    logs = view.get("logs") or []
    items: list[dict] = []

    if ff:
        text = f"{ff['test']} fails: {ff['message']}"
        failure = {"kind": "log", "text": text, "test": ff["test"]}
        found = _log_line(run_id, logs, f"TEST {ff['test']} FAIL")
        if found:
            failure["log"], failure["log_line"] = found
        if ff.get("signal"):
            failure.update(signal=ff["signal"], cycle=ff.get("cycle"))
        items.append(failure)
        if ff.get("signal") and ff.get("observed") is not None and ff.get("cycle") is not None:
            items.append({"kind": "waveform", "text": f"{ff['signal']} holds the wrong value {ff['observed']} "
                          f"(expected {ff['expected']}); the test checked it at cycle {ff['cycle']}.",
                          "signal": ff["signal"], "observed": ff["observed"], "expected": ff.get("expected"),
                          "checked_at": ff["cycle"], "divergence": True})
    else:
        checks = rec.get("initial_checks") or {}
        for name in ("lint", "sim", "synth"):
            part = checks.get(name) or {}
            if part and not part.get("ok", True):
                first = (part.get("summary") or "").splitlines()[0] if part.get("summary") else f"{name} failed"
                items.append({"kind": "log", "text": first, "log": f"{name}.log"})
                break

    for text in diag.get("evidence") or []:
        if ff and f"TEST {ff['test']} FAIL" in text and len(text) < 160:
            continue                      # the failure line itself is already item 1
        items.append(_classify(str(text), diag.get("file", "")))

    diff = rec.get("diff") or ""
    if diff:
        files = sorted(set(re.findall(r"^\+\+\+ b/(\S+)", diff, re.MULTILINE)))
        added = len(re.findall(r"^\+(?!\+\+)", diff, re.MULTILINE))
        removed = len(re.findall(r"^-(?!--)", diff, re.MULTILINE))
        items.append({"kind": "repair", "text": f"The repair changes {added + removed} line{'s' if added + removed != 1 else ''} "
                      f"in {', '.join(files)} (+{added} −{removed}).", "files": files, "added": added, "removed": removed})

    for i, item in enumerate(items, 1):
        item["n"] = i

    def first(pred) -> dict | None:
        return next((it for it in items if pred(it)), None)

    src = first(lambda it: it.get("file") == diag.get("file") and it.get("line")) or \
        first(lambda it: it["kind"] == "source")
    root = first(lambda it: it["kind"] == "fact") or src
    verify = (rec.get("verify") or [{}])[-1] or {}
    seeds = verify.get("seeds") or []
    gate_verify = next((g for g in (view.get("gate") or {}).get("items", []) if g["key"] == "verify"), None)
    path = {
        "failure": {"n": items[0]["n"], "label": f"{ff['test']} fails" if ff else items[0]["text"][:40]} if items else None,
        "divergence": ({"n": d["n"], "signal": d["signal"], "observed": d["observed"], "checked_at": d["checked_at"]}
                       if (d := first(lambda it: it.get("divergence"))) else None),
        "source": {"n": src["n"], "file": src["file"], "line": src.get("line")} if src else
                  ({"n": None, "file": diag["file"], "line": diag.get("line")} if diag.get("file") else None),
        "root_cause": {"n": root["n"] if root else None,
                       "label": (diag.get("title") or CATEGORY_LABEL.get(diag.get("category", ""), "")).strip()} if diag else None,
        "repair": ({"n": r["n"], "added": r["added"], "removed": r["removed"]} if (r := first(lambda it: it["kind"] == "repair")) else None),
        "verified": ({"ok": bool(verify.get("ok")), "k": sum(1 for s in seeds if s.get("ok")) if seeds else (1 if verify.get("ok") else 0),
                      "n": len(seeds) or 1, "deterministic": bool(seeds and seeds[0].get("deterministic")),
                      "label": gate_verify["label"] if gate_verify else ""} if verify else None),
    }
    head, detail = titles.headline_parts(diag)
    return {"items": items, "path": path, "headline": head, "explanation": detail, "title": titles.short_title(diag, ff or None)}
