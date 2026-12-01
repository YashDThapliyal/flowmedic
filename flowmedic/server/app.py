"""HTTP API for the review UI. Local only (bind 127.0.0.1). Read endpoints serve run records,
events, files from a run's own working copy, logs, waveform windows and results; write endpoints
start live runs, steer them, and record the engineer's decision. Nothing under bench/_answers/ is
ever read or served (data.safe_path)."""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

import time

from flowmedic import docker
from flowmedic.config import ROOT, RUNS_DIR, TRACES_DIR, get_settings
from flowmedic.server import data, results, store, views
from flowmedic.server.live import LiveRuns, control

UI_DIST = ROOT / "ui" / "dist"
DOCKER_CHECK_TTL_S = 15
_docker_seen: dict[str, float | bool] = {"at": 0.0, "ok": False}


def docker_ok() -> bool:
    """Whether the Docker daemon answers, cached for a few seconds (the sidebar polls it)."""
    if time.monotonic() - float(_docker_seen["at"]) > DOCKER_CHECK_TTL_S:
        _docker_seen.update(at=time.monotonic(), ok=docker.docker_running())
    return bool(_docker_seen["ok"])


def actor() -> str:
    """Who the audit log records: FLOWMEDIC_USER when set, else "engineer"."""
    return get_settings().user or "engineer"
MAX_WAVE_WINDOW = 400


class StartRun(BaseModel):
    case_id: str
    model: str = "dev"
    seeds: int = Field(3, ge=1, le=8)          # bounded: each seed is a full check run
    note: str = Field("", max_length=500)      # "Start Run with Note": steers the run from its first node


class Control(BaseModel):
    stop: bool | None = None
    pause_before_apply: bool | None = None
    steer: str | None = None


class Triage(BaseModel):
    action: str
    case_ids: list[str]
    value: str = ""


class Review(BaseModel):
    decision: str
    note: str = ""


def cell_count(log: str) -> int | None:
    found = re.findall(r"Number of cells:\s+(\d+)", log)
    return int(found[-1]) if found else None


def create_app() -> FastAPI:
    app = FastAPI(title="FlowMedic review UI", docs_url=None, redoc_url=None)
    # Local tool: only answer requests addressed to this machine (blocks DNS rebinding to the
    # POST routes, e.g. /api/live, which spends LLM money).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
    live = LiveRuns()
    live.restore()                       # pending reviews survive a server restart

    @app.exception_handler(data.Forbidden)
    async def forbidden(_: Request, exc: data.Forbidden):
        return JSONResponse({"error": str(exc)}, status_code=403)

    @app.exception_handler(FileNotFoundError)
    async def missing(_: Request, exc: FileNotFoundError):
        return JSONResponse({"error": f"not found: {exc}"}, status_code=404)

    @app.get("/api/health")
    def health(docker_status: bool = True):
        settings = get_settings()
        return {"ok": True, "docker": docker_ok() if docker_status else None, "user": settings.user,
                "spend_usd": data.live_spend(), "cap_usd": settings.max_usd}

    @app.get("/api/queue")
    def queue():
        rows = []
        for r in data.queue(store.approved_bins(), store.triage_state()):
            lv = live.get(r["run_id"])
            state = ("awaiting_review" if lv and lv.awaiting_review else "investigating" if lv and not lv.decided.is_set()
                     else "interrupted") if r["outcome"] == "running" else ""
            rows.append({**r, "live_state": state})
        return {"rows": rows}

    @app.get("/api/runs/{run_id}")
    def run(run_id: str):
        lv = live.get(run_id)
        view = data.run_view(run_id, {"awaiting_review": lv.awaiting_review} if lv else None)
        view["awaiting_review"] = bool(lv and lv.awaiting_review)
        view["false_fix"] = views.false_fix_view(view["record"], view.get("scored"))
        view["scored"] = views.public_score(view.get("scored"))
        view["work_dir"] = str(data.run_dir(run_id) / "work")          # for "open in editor" links (local tool)
        view["consulted"] = views.consulted_items(view.get("events") or [], view["record"].get("diagnosis"))
        ctl = data.run_dir(run_id) / "control.json"
        view["control"] = json.loads(ctl.read_text()) if lv and ctl.exists() else None    # live runs: stop / pause / steer state
        return view

    @app.get("/api/runs/{run_id}/evidence")
    def run_evidence(run_id: str):
        lv = live.get(run_id)
        view = data.run_view(run_id, {"awaiting_review": lv.awaiting_review} if lv else None)
        return views.evidence(run_id, view)

    @app.get("/api/runs/{run_id}/index")
    def run_index(run_id: str):
        """Files and signal names of a run's design, for ⌘K search (case as given; works offline)."""
        from flowmedic import design_graph as dg
        base = data.base_copy(run_id)
        files = sorted(str(p.relative_to(base)) for top in ("rtl", "tb", "flow") if (base / top).is_dir()
                       for p in (base / top).rglob("*") if p.is_file() and not p.is_symlink())
        signals = []
        try:
            graph = dg.load_graph(base, "networkx")
            for name in graph.names():
                info = graph.info(name)
                short = name.split(".", 1)[1] if "." in name else name
                signals.append({"name": short, "module": info.module if info else "", "width": info.width if info else 0,
                                "src": info.src if info else ""})
        except dg.GraphUnavailable:
            pass
        return {"files": files, "signals": signals}

    @app.get("/api/runs/{run_id}/stream")
    async def stream(run_id: str):
        path = data.run_dir(run_id) / "events.jsonl"

        async def gen():
            sent = 0
            for _ in range(60 * 60 * 2):                     # at most 1 h at 0.5 s
                lines = path.read_text(errors="replace").splitlines() if path.exists() else []
                for line in lines[sent:]:
                    yield f"data: {line}\n\n"
                    if '"type": "done"' in line:
                        return
                sent = len(lines)
                lv = live.get(run_id)
                yield f"event: state\ndata: {json.dumps({'awaiting_review': bool(lv and lv.awaiting_review)})}\n\n"
                await asyncio.sleep(0.5)
        return StreamingResponse(gen(), media_type="text/event-stream")

    @app.get("/api/runs/{run_id}/file")
    def file(run_id: str, path: str, rev: str = "base"):
        return {"path": path, "rev": rev, "text": data.file_at(run_id, path, "fix" if rev == "fix" else "base")}

    @app.get("/api/runs/{run_id}/log/{name}")
    def log(run_id: str, name: str):
        return {"name": name, "text": data.log_text(run_id, name)}

    @app.get("/api/runs/{run_id}/waveform")
    def waveform(run_id: str, signals: str, start: int, end: int, rev: str = "base"):
        from flowmedic.probe import ProbeError, probe_values
        names = [s for s in signals.split(",") if s.strip()][:8]
        if end - start > MAX_WAVE_WINDOW:
            raise HTTPException(400, f"window too large (max {MAX_WAVE_WINDOW} cycles)")
        copy = data.fix_copy(run_id) if rev == "fix" else data.base_copy(run_id)
        try:
            v = probe_values(copy, names, max(0, start), end)
        except ProbeError as exc:
            raise HTTPException(400, str(exc))
        return {**v, "simulator": "Icarus Verilog 12 (4-state)", "rev": "fix" if rev == "fix" else "base",
                "design": "with the fix" if rev == "fix" else "as given (before the fix)"}

    @app.get("/api/runs/{run_id}/origin")
    def origin(run_id: str, signal: str, value: str, before: int):
        """When did `signal` take the observed (wrong) value? See views.value_origin."""
        data.run_dir(run_id)
        if not re.match(r"^[\w.\[\]]{1,120}$", signal) or not 0 <= before <= 10_000_000:
            raise HTTPException(400, "bad signal or cycle")
        return views.value_origin(run_id, signal, value, before)

    @app.get("/api/runs/{run_id}/driver")
    def driver(run_id: str, signal: str):
        """Where a signal is driven (design graph on the case as given): file:line of the logic."""
        from flowmedic import design_graph as dg
        try:
            graph = dg.load_graph(data.base_copy(run_id), "networkx")
            name = graph.resolve(signal)
            info = graph.info(name)
            edges = graph.in_edges(name)
        except (dg.GraphUnavailable, KeyError) as exc:
            raise HTTPException(404, str(exc))
        srcs = [c.split("@")[1] for e in edges for c in e.cells if "@" in c and c.split("@")[1]]
        loc = srcs[0] if srcs else (info.src if info else "")
        file, _, line = loc.partition(":")
        return {"signal": name, "file": file, "line": int(line) if line.isdigit() else None, "declared": info.src if info else ""}

    @app.get("/api/runs/{run_id}/cells")
    def cells(run_id: str):
        from flowmedic.checks import run_synth
        d = data.run_dir(run_id)
        cache = d / "ui_cells.json"
        if cache.exists():
            return json.loads(cache.read_text())
        base = run_synth(data.base_copy(run_id), log_dir=d / "ui_logs")
        before = cell_count((ROOT / base.log_path).read_text(errors="replace")) if base.log_path else None
        rec = data.record(run_id)
        after = None
        if (rec.get("verify") or [{}])[-1].get("ok"):
            fixed = run_synth(d / "work", log_dir=d / "ui_logs_fix")
            after = cell_count((ROOT / fixed.log_path).read_text(errors="replace")) if fixed.log_path else None
        out = {"before": before, "after": after}
        cache.write_text(json.dumps(out))
        return out

    @app.get("/api/runs/{run_id}/graph")
    def graph(run_id: str, k: int = 2):
        return views.graph_cone(run_id, data.base_copy(run_id), max(1, min(k, 3)))

    @app.get("/api/compare/{case_id}")
    def compare(case_id: str, model: str | None = None):
        if not data.CASE_ID.match(case_id):
            raise data.Forbidden("bad case id")
        return views.compare(case_id, model)

    @app.get("/api/explorer")
    def explorer():
        return views.explorer()

    @app.get("/api/performance")
    def performance_data(split: str = "", model: str = "", condition: str = "", design: str = ""):
        return results.performance(split, model, condition, design)

    @app.get("/api/results")
    def results_data():
        return results.results()

    @app.get("/api/replays")
    def replays():
        out = []
        for p in sorted(TRACES_DIR.glob("*.json")):
            first = json.loads(p.read_text().splitlines()[0])
            out.append({"trace": p.stem, "run_id": first.get("run_id"), "case_id": first.get("case_id")})
        return {"replays": out}

    @app.get("/api/audit")
    def audit():
        res = results.results()
        return {"entries": store.entries(500), "spend_by_model": res.get("totals", {}).get("by_model", {}),
                "scope": ["Runs locally: the API server binds to 127.0.0.1 and the EDA tools run in a local Docker container.",
                          "The only external calls are to the LLM API of the model a run uses.",
                          "The UI never reads the hidden answers or the hidden suite's logs; it shows only outcome labels and the hidden-test categories that scoring recorded.",
                          "Every engineer action (start, steer, stop, review, triage) is recorded here with who and when."]}

    @app.post("/api/triage")
    def do_triage(req: Triage):
        try:
            store.triage(req.action, req.case_ids, req.value, actor=actor())
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"ok": True, "state": {c: store.triage_state().get(c) for c in req.case_ids}}

    @app.get("/api/triage/{case_id}")
    def case_triage(case_id: str):
        return store.triage_state().get(case_id) or store._blank()

    @app.get("/api/bins")
    def signature_bins():
        return {"bins": views.bins(data.queue(store.approved_bins(), store.triage_state()))}

    @app.get("/api/runs/{run_id}/blame")
    def run_blame(run_id: str):
        view = data.run_view(run_id)
        return views.blame(run_id, view["record"], view["case"])

    @app.get("/api/runs/{run_id}/export")
    def run_export(run_id: str):
        view = data.run_view(run_id)
        return Response(views.export_bundle(run_id, view), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{run_id}.zip"'})

    @app.post("/api/live")
    async def start_live(req: StartRun):
        if data.live_spend() >= get_settings().max_usd:
            raise HTTPException(409, "Spend cap reached: raise FLOWMEDIC_MAX_USD to start more live runs")
        run_id = live.start(req.case_id, req.model, req.seeds)
        if req.note.strip():
            control(run_id, {"steer": req.note})
        store.log("start", run_id, req.case_id, {"model": req.model, "note": req.note.strip()}, actor=actor())
        return {"run_id": run_id}

    @app.post("/api/runs/{run_id}/control")
    def steer(run_id: str, req: Control):
        data.run_dir(run_id)
        if not live.get(run_id):
            raise HTTPException(409, "only live runs can be steered")
        ctl = control(run_id, req.model_dump(exclude_none=True))
        store.log("control", run_id, detail=req.model_dump(exclude_none=True), actor=actor())
        return ctl

    @app.post("/api/runs/{run_id}/review")
    def review(run_id: str, req: Review):
        data.run_dir(run_id)
        lv = live.get(run_id)
        if not lv:
            raise HTTPException(409, "replays and finished runs cannot be reviewed")
        rec_sig = ""
        try:
            events = data.events(run_id)
            checks = next((e["results"] for e in events if e.get("type") == "checks"), None)
            rec_sig = data.signature(checks)
        except Exception:  # noqa: BLE001 - the signature is a convenience for bins
            pass
        if req.decision == "approve":       # defense in depth: the gate decides, not just the UI
            gate = data.review_gate(data.record_from_events(data.events(run_id)), {"awaiting_review": lv.awaiting_review})
            if not gate.get("can_approve"):
                raise HTTPException(409, "the review gate is not green; approval is disabled")
        live.decide(run_id, req.decision, req.note)
        store.log(req.decision, run_id, lv.case_id, {"note": req.note, "signature": rec_sig}, actor=actor())
        return {"ok": True}

    # ---- the built UI (single-page app)
    @app.get("/{rest:path}")
    def spa(rest: str):
        if rest.startswith("api/"):
            raise HTTPException(404)
        target = (UI_DIST / rest).resolve()
        if rest and UI_DIST.resolve() in target.parents and target.is_file():
            return FileResponse(target)
        index = UI_DIST / "index.html"
        if not index.exists():
            return JSONResponse({"error": "UI not built: run `make ui-build`"}, status_code=503)
        return FileResponse(index)

    return app


app = create_app()
