// Case view: pinned header, Pip status row, then three resizable panes: the real timeline (left),
// Source / Diff / Log / Waveform tabs (center), and diagnosis + review gate (right).
// Recorded runs play back as a REPLAY (banner, no live agent, approval disabled).
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";
import * as Tabs from "@radix-ui/react-tabs";
import { ChevronLeft, ChevronsRight, History, Pause, Play, RotateCcw, SkipBack, SkipForward, Flag } from "lucide-react";
import { api, type AgentEvent, type RunView } from "../lib/api";
import { initialPip, pipAt, pipReducer } from "../lib/pip";
import { useSetting, useWindowFocus, type AvatarMode } from "../lib/settings";
import { Pip, StatusDot } from "../components/Pip";
import { CodeView } from "../components/CodeView";
import { Waveform } from "../components/Waveform";
import { Inspector } from "../components/Inspector";
import { GraphTab } from "../components/GraphTab";
import { SystemMap } from "../components/SystemMap";
import { useToast } from "../components/Toast";
import { Timeline, buildSteps, type Step } from "../components/Timeline";
import { Button, EmptyState, ErrorState, Select, Skeleton, Tag } from "../components/ui";

type Tab = "source" | "diff" | "log" | "wave" | "graph";

export function CasePage() {
  const { runId = "" } = useParams();
  const [view, setView] = useState<RunView | null>(null);
  const [error, setError] = useState("");
  const [liveEvents, setLiveEvents] = useState<AgentEvent[]>([]);
  const [step, setStep] = useState<number | null>(null); // replay position (number of events shown)
  const [playing, setPlaying] = useState(false);
  const [query] = useSearchParams();
  const [tab, setTab] = useState<Tab>((query.get("tab") as Tab) || "source");
  const [waveExtra, setWaveExtra] = useState<string | null>(null);
  const [showMap, setShowMap] = useSetting<"on" | "off">("fm.casemap", "off");   // mini system map, off by default
  const [cite, setCite] = useState<{ file: string; line?: number } | null>(null);
  const [logTarget, setLogTarget] = useState<LogTarget | null>(null);
  const [avatar] = useSetting<AvatarMode>("fm.avatar", "on");
  const focused = useWindowFocus();
  const [pip, dispatch] = useReducer(pipReducer, initialPip);
  const toast = useToast();

  const load = useCallback(() => api.run(runId).then((v) => { setView(v); setError(""); }).catch((e) => setError(String(e.message || e))), [runId]);
  useEffect(() => {
    setView(null); setLiveEvents([]); setWaveExtra(null);
    const play = query.get("play") === "1";        // demo mode: replay from the start
    const at = query.get("at");                    // permalink: replay position
    setStep(play ? 0 : at !== null && /^\d+$/.test(at) ? Number(at) : null); setPlaying(play);
    if (query.get("tab")) setTab(query.get("tab") as Tab);
    const file = query.get("file");                // permalink: the cited file and line
    setCite(file ? { file, line: Number(query.get("line")) || undefined } : null);
    load();
  }, [load, query.toString()]); // eslint-disable-line react-hooks/exhaustive-deps

  const live = !!view?.live;
  const replay = !!view && !live;

  // Permalink: mirror tab, replay position and cited line into the URL (history.replaceState, so
  // the router does not treat it as a navigation). "Copy permalink" copies window.location.
  useEffect(() => {
    if (!view) return;
    const u = new URL(window.location.href);
    const put = (k: string, v: string | null) => { if (v === null || v === "") u.searchParams.delete(k); else u.searchParams.set(k, v); };
    put("tab", tab === "source" ? null : tab);
    put("at", replay && step !== null && !playing ? String(step) : null);
    put("play", playing ? "1" : null);
    put("file", cite?.file || null);
    put("line", cite?.line ? String(cite.line) : null);
    if (u.href !== window.location.href) window.history.replaceState(window.history.state, "", u);
  }, [view, tab, step, playing, cite, replay]);
  const allEvents = live ? liveEvents : view?.events || [];
  const shownCount = replay ? (step ?? allEvents.length) : allEvents.length;
  const shown = useMemo(() => allEvents.slice(0, shownCount), [allEvents, shownCount]);

  // live: stream events (server-sent events) and refresh the view when the run settles
  useEffect(() => {
    if (!live) return;
    const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/stream`);
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data) as AgentEvent;
      setLiveEvents((prev) => [...prev, ev]);
      dispatch({ type: "event", ev, now: performance.now() });
      if (ev.type === "done" || ev.type === "verify") load();
      // notifications only for "needs you" and "verify done"
      if (ev.type === "verify" && !ev.skipped) toast({ title: ev.ok ? "Verify done: checks pass" : "Verify done: the fix was rejected", body: runId });
      if (ev.type === "node_start" && ev.node === "human_review") toast({ title: "Needs you: ready for review", body: runId });
      if (ev.type === "done" && ev.outcome === "escalated") toast({ title: "Needs you: escalated", body: String(ev.reason || runId).slice(0, 120) });
    };
    es.addEventListener("state", (m) => {
      const s = JSON.parse((m as MessageEvent).data);
      setView((v) => (v && v.awaiting_review !== s.awaiting_review ? { ...v, awaiting_review: s.awaiting_review } : v));
    });
    return () => es.close();
  }, [live, runId, load, toast]);

  // Pip: live runs go through the dwell reducer; replays show the state at the replay position
  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => dispatch({ type: "tick", now: performance.now() }), 100);
    return () => clearInterval(t);
  }, [live]);
  const pipState = live ? pip : pipAt(shown);

  // replay playback
  useEffect(() => {
    if (!playing || !replay) return;
    if (shownCount >= allEvents.length) { setPlaying(false); return; }
    const t = setTimeout(() => setStep(shownCount + 1), 450);
    return () => clearTimeout(t);
  }, [playing, replay, shownCount, allEvents.length]);

  const steps = useMemo(() => buildSteps(shown, live), [shown, live]);
  const decide = useCallback(async (d: "approve" | "reject" | "escalate") => {
    await api.review(runId, d).catch((e) => setError(String(e.message || e)));
    load();
  }, [runId, load]);

  // keyboard: l = log, [ and ] step the replay, a/r/e decide when allowed
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest("input, textarea, select, [contenteditable], .cm-editor")) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "l") setTab("log");
      else if (e.key === "[" && replay) setStep(Math.max(0, shownCount - 1));
      else if (e.key === "]" && replay) setStep(Math.min(allEvents.length, shownCount + 1));
      else if (view?.awaiting_review && !replay && (e.key === "r" || e.key === "e")) decide(e.key === "r" ? "reject" : "escalate");
      else if (view?.awaiting_review && !replay && e.key === "a" && view.gate.can_approve) decide("approve");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [replay, shownCount, allEvents.length, view, decide]);

  if (error && !view) return <ErrorState title="This run could not load" body={error} />;
  if (!view) return <div className="flex flex-col gap-3 p-6"><Skeleton className="h-10" /><Skeleton className="h-16" /><Skeleton className="h-96" /></div>;

  const rec = view.record;
  // In a replay, the inspector shows only what has happened up to the current event.
  const replayDone = !replay || shownCount >= allEvents.length;
  const inspectorView = replayDone ? view : replayView(view, shown);
  const lastUsage = [...allEvents].reverse().find((e) => e.usage)?.usage as typeof rec.usage | undefined;
  const usage = rec.usage?.input_tokens ? rec.usage : lastUsage || rec.usage || {};
  const shownUsage = [...shown].reverse().find((e) => e.usage)?.usage as typeof rec.usage | undefined;
  const meterUsage = replayDone ? usage : shownUsage;
  const cached = meterUsage?.input_tokens ? Math.round(((meterUsage.cached_tokens || 0) / meterUsage.input_tokens) * 100) : 0;
  const sim = rec.versions?.iverilog ? rec.versions.iverilog.replace(/^Icarus Verilog version ([\d.]+).*/, "Icarus $1") : "Icarus 12.0";
  const caseLabel = `${view.case.design || ""} · ${view.case.case_id}`;
  const openCite = (file: string, line?: number) => { setCite({ file, line }); setTab("source"); };
  const openLog = (name: string) => { setLogTarget({ name, seq: Date.now() }); setTab("log"); };
  const runActive = live && !["fixed", "rejected", "stopped", "escalated", "not_fixed", "error", "budget_exceeded"].includes(rec.outcome || "");
  const animate = runActive && focused && pipState.mode !== "needs_you";

  return (
    <div className="flex h-full flex-col">
      {replay && (
        <div role="note" data-testid="replay-banner"
             className="flex h-8 shrink-0 items-center gap-2 px-4 text-[12px] font-semibold tracking-wide"
             style={{ background: "var(--label)", color: "var(--bg)" }}>
          <History size={14} aria-hidden="true" />
          REPLAY · recorded {view.replay_recorded.replace("T", " ") || "earlier"} · no live agent (waveforms re-simulate locally)
          <span className="ml-2 font-normal opacity-75">Approval is disabled</span>
        </div>
      )}
      {view.escalated && (
        <div role="status" className="flex shrink-0 items-center gap-2 border-b border-sep bg-warn-tint px-4 py-2 text-[13px]">
          <Flag size={16} className="text-warn" aria-hidden="true" />
          <span><strong className="font-semibold">Escalated for human review.</strong>{" "}
            {view.engineer?.decision === "escalate" ? "You escalated this fix." :
              `The agent judged that a person should look${view.escalation ? `: ${view.escalation.replace(/_/g, " ")}` : ""}. This is a valid outcome, not a failure.`}</span>
        </div>
      )}

      <header className="flex h-12 shrink-0 flex-wrap items-center gap-3 border-b border-sep px-4">
        <Link to="/" aria-label="Back to queue" className="inline-flex size-7 items-center justify-center rounded-[6px] text-label hover:bg-bg-2">
          <ChevronLeft size={20} strokeWidth={1.5} aria-hidden="true" />
        </Link>
        <nav aria-label="Breadcrumb" className="flex items-center gap-1.5">
          <Link to="/" className="text-label-2 hover:text-label">Queue</Link>
          <span aria-hidden="true" className="text-label-3">/</span>
          <h1 className="t-headline">{caseLabel}</h1>
        </nav>
        {view.case.tier && <Tag>{view.case.tier}{rec.initial_checks ? ` · ${failingStage(rec.initial_checks)}` : ""}</Tag>}
        {replay && view.scored?.label && (                       // the benchmark's verdict, which can differ from the agent's own
          <span title="How offline scoring (with hidden tests) judged this run">
            <Tag tone={view.scored.label === "fixed" || view.scored.label === "escalated correctly" ? "ok" : view.scored.label === "root cause only" ? "warn" : "err"}>
              scored: {view.scored.label}
            </Tag>
          </span>
        )}
        <div className="flex-1" />
        <Button aria-pressed={showMap === "on"} onClick={() => setShowMap(showMap === "on" ? "off" : "on")} data-testid="map-toggle">System map</Button>
        <Link to={`/compare/${encodeURIComponent(view.case.case_id)}${rec.model ? `?model=${encodeURIComponent(rec.model)}` : ""}`}
              className="inline-flex h-7 items-center rounded-[6px] border border-sep px-2.5 text-label hover:bg-bg-2">Compare with one-shot</Link>
        {replay && (
          <div className="flex items-center gap-1" aria-label="Replay controls">
            <span className="t-caption tnum mr-2 text-label-2">event {shownCount} of {allEvents.length}</span>
            <Button variant="ghost" aria-label="Restart replay" onClick={() => { setStep(0); setPlaying(true); }}><RotateCcw size={20} strokeWidth={1.5} aria-hidden="true" /></Button>
            <Button variant="ghost" aria-label="Step back ([)" onClick={() => setStep(Math.max(0, shownCount - 1))}><SkipBack size={20} strokeWidth={1.5} aria-hidden="true" /></Button>
            <Button variant="ghost" aria-label={playing ? "Pause replay" : "Play replay"} onClick={() => { if (shownCount >= allEvents.length) setStep(0); setPlaying(!playing); }}>
              {playing ? <Pause size={20} strokeWidth={1.5} aria-hidden="true" /> : <Play size={20} strokeWidth={1.5} aria-hidden="true" />}
            </Button>
            <Button variant="ghost" aria-label="Step forward (])" data-testid="step-forward" onClick={() => setStep(Math.min(allEvents.length, shownCount + 1))}><SkipForward size={20} strokeWidth={1.5} aria-hidden="true" /></Button>
            <Button variant="ghost" aria-label="Jump to the end" onClick={() => { setPlaying(false); setStep(null); }}><ChevronsRight size={20} strokeWidth={1.5} aria-hidden="true" /></Button>
          </div>
        )}
      </header>

      <section aria-label="Agent status" className="flex shrink-0 flex-wrap items-center gap-3 border-b border-sep px-4 py-3">
        {avatar === "focus" ? <StatusDot mode={pipState.mode} /> : <Pip mode={pipState.mode} size={32} animate={animate} />}
        <div className="flex min-w-0 flex-[1_1_220px] flex-col gap-0.5">
          <p role="status" aria-live="polite" className="t-headline" data-testid="pip-status">{pipState.headline}</p>
          <p className="truncate text-label-2">{pipState.detail || (replayDone ? outcomeLine(rec.outcome, rec.reason) : "")}</p>
        </div>
        <div className="t-caption tnum flex flex-wrap items-center gap-4 text-label-2" aria-label="Run meters">
          <span title="Elapsed">{fmtTime(replayDone ? rec.wall_s : Number(shown[shown.length - 1]?.t || 0))} elapsed</span>
          {meterUsage ? <>
            <span>${(meterUsage.cost_usd || 0).toFixed(3)}</span>
            <span title="Tokens in / out, share of input served from the prompt cache">
              {((meterUsage.input_tokens || 0) / 1000).toFixed(1)}k tokens in · {((meterUsage.output_tokens || 0) / 1000).toFixed(1)}k out · {cached}% cached</span>
          </> : <span>cost shown at the end of the replay</span>}
          <span>{rec.model || "?"} · {sim}</span>
        </div>
        {live && runActive && !view.awaiting_review && <LiveControls runId={runId} />}
      </section>
      {(showMap === "on" || query.get("map") === "1") && (
        <section aria-label="System map (mini)" className="flex shrink-0 items-center gap-4 border-b border-sep px-4 py-2">
          <div className="w-[360px]"><SystemMap events={shown} compact /></div>
          <Link to={`/system/${encodeURIComponent(runId)}`} className="t-caption text-label-2 hover:text-label hover:underline">Open the full system map</Link>
        </section>
      )}

      <PanelGroup direction="horizontal" className="min-h-0 flex-1" autoSaveId="fm.case.panes">
        <Panel defaultSize={22} minSize={16} className="flex flex-col bg-bg-3">
          <div className="flex flex-col gap-1 border-b border-sep px-4 py-3">
            <h2 className="t-headline">Timeline</h2>
            <p className="t-caption text-label-2">{progressLine(steps)}</p>
          </div>
          <div className="min-h-0 flex-1 overflow-auto p-2" tabIndex={0} aria-label="Timeline events">
            {steps.length ? <Timeline steps={steps} casePath={rec.case_path || view.case.case_id} onLog={(n) => openLog(view.logs.includes(n) ? n : view.logs[0])}
                                      onOpen={(s: Step) => { if (s.tool?.name === "probe_signals") setTab("wave"); }} />
              : <EmptyState pip={false} title="No steps yet" body={replay ? "The run is setting up its working copy. Step forward or press play." : "The run is starting."} />}
            {!!rec.diagnosis?.evidence?.length && shownCount === allEvents.length && (
              <div className="mt-3 flex flex-col gap-1.5 border-t border-sep px-2 pt-3">
                <h3 className="t-eyebrow">Evidence</h3>
                <ul className="flex flex-col gap-1.5">
                  {rec.diagnosis.evidence.map((e, i) => <Evidence key={i} text={e} onCite={openCite} onCycle={() => setTab("wave")} />)}
                </ul>
              </div>
            )}
          </div>
        </Panel>
        <PanelResizeHandle className="w-px bg-sep data-[resize-handle-state=hover]:bg-accent data-[resize-handle-state=drag]:bg-accent" />
        <Panel defaultSize={50} minSize={30} className="flex flex-col">
          <Center view={inspectorView} tab={tab} setTab={setTab} cite={cite} onCite={openCite} waveExtra={waveExtra} logTarget={logTarget}
                  onWave={(sig) => { setWaveExtra(sig); setTab("wave"); }} />
        </Panel>
        <PanelResizeHandle className="w-px bg-sep data-[resize-handle-state=hover]:bg-accent data-[resize-handle-state=drag]:bg-accent" />
        <Panel defaultSize={28} minSize={20}>
          <Inspector view={inspectorView} replay={replay} onCite={openCite} onDecide={decide} />
        </Panel>
      </PanelGroup>
    </div>
  );
}

function failingStage(c: { lint?: { ok: boolean; summary: string }; sim?: { ok: boolean }; synth?: { ok: boolean } }): string {
  if (c.lint && !c.lint.ok && c.lint.summary.includes("flow config")) return "flow";
  return (["lint", "sim", "synth"] as const).find((k) => c[k] && !c[k]!.ok) || "passing";
}
function fmtTime(s?: number): string {
  const t = Math.round(s || 0);
  return `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
}
function outcomeLine(o?: string, r?: string): string {
  return o ? `${o.replace(/_/g, " ")}${r ? `: ${r}` : ""}` : "";
}
function progressLine(steps: Step[]): string {
  const tools = steps.filter((s) => s.kind === "tool").length;
  const rejected = steps.filter((s) => s.kind === "rejected").length;
  const last = [...steps].reverse().find((s) => s.kind !== "tool");
  return `${last ? last.title : "Starting"} · ${tools} tool call${tools === 1 ? "" : "s"}${rejected ? ` · ${rejected} fix${rejected > 1 ? "es" : ""} rejected by the checks` : ""}`;
}

function Evidence({ text, onCite, onCycle }: { text: string; onCite: (f: string, l?: number) => void; onCycle: () => void }) {
  const loc = text.match(/((?:rtl|tb|flow)\/[\w./-]+):(\d+)/);
  const cyc = /\bcycle\s+\d+/i.test(text);
  return (
    <li className="t-caption flex flex-col gap-0.5 text-label-2">
      <span className="text-label">{text}</span>
      <span className="flex gap-3">
        {loc && <button type="button" className="mono text-accent hover:underline" onClick={() => onCite(loc[1], Number(loc[2]))}>{loc[1]}:{loc[2]}</button>}
        {cyc && <button type="button" className="text-accent hover:underline" onClick={onCycle}>Show in waveform</button>}
      </span>
    </li>
  );
}

function LiveControls({ runId }: { runId: string }) {
  const [paused, setPaused] = useState(false);
  const [note, setNote] = useState("");
  return (
    <div className="flex flex-wrap items-center gap-2">
      <form className="flex items-center gap-1.5" onSubmit={(e) => { e.preventDefault(); if (note.trim()) { api.control(runId, { steer: note }); setNote(""); } }}>
        <input value={note} onChange={(e) => setNote(e.target.value)} aria-label="Steer the agent (applied at the next step)"
               placeholder="Steer the agent" className="h-7 w-44 rounded-[6px] border border-sep bg-bg px-2.5 outline-none focus:border-accent" />
      </form>
      <Button aria-pressed={paused} onClick={() => { api.control(runId, { pause_before_apply: !paused }); setPaused(!paused); }}>
        {paused ? "Resume" : "Pause before applying"}
      </Button>
      <Button onClick={() => api.control(runId, { stop: true })}>Stop</Button>
    </div>
  );
}

function Center({ view, tab, setTab, cite, onCite, waveExtra, onWave, logTarget }: { view: RunView; tab: Tab; setTab: (t: Tab) => void;
  logTarget: LogTarget | null;
  cite: { file: string; line?: number } | null; onCite: (f: string, l?: number) => void; waveExtra: string | null;
  onWave: (signal: string) => void }) {
  const d = view.record.diagnosis || {};
  const file = cite?.file || d.file || "";
  const line = cite ? cite.line : d.line;
  const diffFiles = useMemo(() => Array.from(new Set((view.record.diff || "").match(/^\+\+\+ b\/(\S+)/gm)?.map((m) => m.slice(6)) || [])), [view.record.diff]);
  const tabCls = "h-7 rounded-[6px] px-3 text-label-2 data-[state=active]:bg-fill data-[state=active]:font-semibold data-[state=active]:text-label hover:text-label";
  return (
    <Tabs.Root value={tab} onValueChange={(v) => setTab(v as Tab)} className="flex min-h-0 flex-1 flex-col">
      <Tabs.List aria-label="Evidence views" className="flex shrink-0 gap-1 border-b border-sep px-4 py-2.5">
        <Tabs.Trigger value="source" className={tabCls}>Source</Tabs.Trigger>
        <Tabs.Trigger value="diff" className={tabCls}>Diff</Tabs.Trigger>
        <Tabs.Trigger value="wave" className={tabCls}>Waveform</Tabs.Trigger>
        <Tabs.Trigger value="graph" className={tabCls}>Graph</Tabs.Trigger>
        <Tabs.Trigger value="log" className={tabCls}>Log</Tabs.Trigger>
      </Tabs.List>
      <Tabs.Content value="source" className="min-h-0 flex-1 outline-none">
        {file.startsWith("rtl/") || file.startsWith("flow/") || file.startsWith("tb/")
          ? <FileView runId={view.run_id} file={file} line={line} />
          : <EmptyState pip={false} title="No file cited yet" body="Source opens at the first line the agent cites." />}
      </Tabs.Content>
      <Tabs.Content value="diff" className="min-h-0 flex-1 overflow-auto outline-none">
        {diffFiles.length ? diffFiles.map((f) => <DiffView key={f} runId={view.run_id} file={f} hasFix={!!(view.record.verify || []).length} diff={view.record.diff || ""} />)
          : <EmptyState pip={false} title="No fix proposed" body={view.escalated ? "The run was escalated instead of patched." : "This run ended before a fix."} />}
      </Tabs.Content>
      <Tabs.Content value="wave" className="min-h-0 flex-1 overflow-auto p-6 outline-none">
        <WaveTab view={view} onCite={onCite} extra={waveExtra} />
      </Tabs.Content>
      <Tabs.Content value="graph" className="min-h-0 flex-1 outline-none">
        <GraphTab runId={view.run_id} onCite={onCite} onWave={onWave} />
      </Tabs.Content>
      <Tabs.Content value="log" className="min-h-0 flex-1 outline-none">
        <LogView view={view} target={logTarget} />
      </Tabs.Content>
    </Tabs.Root>
  );
}

function FileView({ runId, file, line }: { runId: string; file: string; line?: number }) {
  const [rev, setRev] = useState<"base" | "fix">("base");
  const [text, setText] = useState<string | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { setText(null); setErr(""); api.file(runId, file, rev).then((r) => setText(r.text)).catch((e) => setErr(String(e.message))); }, [runId, file, rev]);
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-3 border-b border-sep px-4 py-2">
        <span className="mono t-caption text-label-2">{file}{line ? `:${line}` : ""}</span>
        <div className="flex-1" />
        <div role="radiogroup" aria-label="Version" className="flex rounded-[8px] bg-bg-2 p-0.5">
          {(["base", "fix"] as const).map((r) => (
            <button key={r} type="button" role="radio" aria-checked={rev === r} onClick={() => setRev(r)}
                    className={`t-caption h-6 rounded-[6px] px-2.5 ${rev === r ? "bg-bg font-semibold text-label" : "text-label-2"}`}>
              {r === "base" ? "As given" : "With fix"}
            </button>
          ))}
        </div>
      </div>
      <div className="min-h-0 flex-1">
        {err ? <ErrorState title="File unavailable" body={err} /> : text === null ? <div className="p-4"><Skeleton className="h-64" /></div>
          : <CodeView text={text} line={rev === "base" ? line : undefined} label={`${file} (${rev === "base" ? "as given" : "with fix"})`} />}
      </div>
    </div>
  );
}

function DiffView({ runId, file, hasFix, diff }: { runId: string; file: string; hasFix: boolean; diff: string }) {
  const [texts, setTexts] = useState<{ base: string; fix: string } | null>(null);
  useEffect(() => {
    if (!hasFix) return;
    Promise.all([api.file(runId, file, "base"), api.file(runId, file, "fix")])
      .then(([b, f]) => setTexts({ base: b.text, fix: f.text })).catch(() => setTexts(null));
  }, [runId, file, hasFix]);
  return (
    <div className="border-b border-sep">
      <div className="mono t-caption border-b border-sep bg-bg-3 px-4 py-2 text-label-2">{file}</div>
      <div className="h-[60vh]">
        {texts ? <CodeView text={texts.fix} original={texts.base} label={`Diff of ${file}`} line={firstHunkLine(diff, file)} />
          : <pre tabIndex={0} className="mono overflow-auto p-4 text-[12px] leading-5">{diff}</pre>}
      </div>
    </div>
  );
}

function WaveTab({ view, onCite, extra }: { view: RunView; onCite: (f: string, l?: number) => void; extra: string | null }) {
  const ff = view.first_failure;
  // Testbenches that capture outputs and check them at the end report the check's cycle; find
  // when the failing signal actually took the observed value, and show that moment instead.
  const [origin, setOrigin] = useState<{ found: boolean; cycle?: number } | "loading" | null>(null);
  useEffect(() => {
    if (!ff?.signal || ff.observed === undefined || ff.cycle === undefined) { setOrigin(null); return; }
    setOrigin("loading");
    const q = new URLSearchParams({ signal: ff.signal, value: String(ff.observed), before: String(ff.cycle) });
    fetch(`/api/runs/${encodeURIComponent(view.run_id)}/origin?${q}`).then((r) => r.json())
      .then((d) => setOrigin(d && typeof d.found === "boolean" ? d : { found: false })).catch(() => setOrigin({ found: false }));
  }, [view.run_id, ff?.signal, ff?.observed, ff?.cycle]);
  const divergence = origin && origin !== "loading" && origin.found ? origin.cycle! : ff?.cycle;
  const earlier = divergence !== undefined && ff?.cycle !== undefined && divergence !== ff.cycle;
  // Prefer the probe whose window covers the divergence; otherwise center on it.
  const covering = [...view.probes].reverse().find((p) => divergence !== undefined && p.start <= divergence && divergence <= p.end);
  const probe = covering || view.probes[view.probes.length - 1];
  const useProbeWindow = !!probe && (divergence === undefined || !!covering);
  const base = probe ? probe.signals.slice(0, 8) : ff?.signal ? [ff.signal] : [];
  const signals = extra ? [extra.replace(/^[^.]+\./, ""), ...base.filter((s) => s !== extra)].slice(0, 8) : base;
  const center = divergence ?? (probe ? Math.round((probe.start + probe.end) / 2) : undefined);
  const start = useProbeWindow ? Math.max(0, probe!.start - 8) : Math.max(0, (center ?? 0) - 24);
  const end = useProbeWindow ? Math.min(probe!.end + 8, start + 400) : (center ?? 0) + 24;
  const [msg, setMsg] = useState("");
  const jump = useRef(async (signal: string) => {
    setMsg("");
    try {
      const r = await fetch(`/api/runs/${encodeURIComponent(view.run_id)}/driver?signal=${encodeURIComponent(signal)}`);
      const d = await r.json();
      if (r.ok && d.file) onCite(d.file, d.line ?? undefined);
      else setMsg(d.detail || `No driver found for ${signal}`);
    } catch { setMsg("The design graph is unavailable for this case."); }
  });
  if (origin === "loading") return <div className="flex flex-col gap-3 p-1"><Skeleton className="h-8 w-80" />{signals.map((sg) => <Skeleton key={sg} className="h-9" />)}</div>;
  if (!signals.length) return <EmptyState pip={false} title="No signals to show" body="The agent did not probe signals, and the failing test names no signal (transaction-level failures report only values)." />;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline gap-3">
        <h2 className="t-section">{ff?.signal && divergence !== undefined
          ? (earlier ? `${ff.signal} takes the wrong value at cycle ${divergence}` : `${ff.signal} diverges at cycle ${divergence}`) : "Probed signals"}</h2>
        <span className="t-caption text-label-2">{useProbeWindow ? "the agent's probe window, padded" : probe ? "the agent's probed signals, around the divergence" : "around the divergence"}</span>
      </div>
      {earlier && (
        <p className="t-caption max-w-2xl text-label-2" data-testid="origin-note">
          The test reported the failure at cycle {ff!.cycle}, when it checked the captured outputs; the wrong value was written at cycle {divergence} (found by re-simulating).
        </p>
      )}
      <Waveform runId={view.run_id} signals={signals} start={start} end={end}
                cursor={center !== undefined ? { cycle: center, signal: ff?.signal, expected: ff?.expected, observed: ff?.observed } : undefined}
                onJump={(s) => jump.current(s)} />
      {msg && <p className="t-caption text-label-2">{msg}</p>}
      <p className="t-caption text-label-2">Click a signal name to open the line that drives it.</p>
    </div>
  );
}

export type LogTarget = { name: string; seq: number };
const ERROR_LINE = /FAIL|ERROR|%Error|Error:|%Warning/;

function LogView({ view, target }: { view: RunView; target: LogTarget | null }) {
  const [name, setName] = useState(view.logs.includes("sim.log") ? "sim.log" : view.logs[0] || "");
  const [text, setText] = useState<string | null>(null);
  const [focusLine, setFocusLine] = useState<number | null>(null);
  useEffect(() => { if (target && view.logs.includes(target.name)) setName(target.name); }, [target, view.logs]);
  useEffect(() => { if (name) api.log(view.run_id, name).then((r) => setText(r.text)).catch(() => setText("")); }, [view.run_id, name]);
  useEffect(() => {                       // a summary linked here: jump to the first error line
    if (!target || text === null || target.name !== name) return;
    const idx = text.split("\n").findIndex((l) => ERROR_LINE.test(l));
    const n = idx >= 0 ? idx + 1 : 1;
    setFocusLine(n);
    document.getElementById(`L${n}`)?.scrollIntoView({ block: "center" });
  }, [target, text, name]);
  if (!view.logs.length) return <EmptyState pip={false} title="No logs for this run" />;
  const lines = (text || "").split("\n");
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-sep px-4 py-2">
        <label className="t-caption text-label-2" htmlFor="logsel">Log</label>
        <Select id="logsel" value={name} onChange={(e) => setName(e.target.value)}>
          {view.logs.map((l) => <option key={l}>{l}</option>)}
        </Select>
        <span className="t-caption text-label-2">The full log from the last check run of this run</span>
      </div>
      <pre tabIndex={0} className="mono t-readable min-h-0 flex-1 overflow-auto py-2 text-[12px] leading-5" aria-label={`Log ${name}`}>
        {text === null ? "" : lines.map((l, i) => (
          <span key={i} id={`L${i + 1}`} className={`block px-4 ${/FAIL|ERROR|%Error|Error:/.test(l) ? "bg-err-tint" : ""} ${focusLine === i + 1 ? "outline outline-1 outline-accent" : ""}`}>
            <span className="mr-4 inline-block w-10 select-none text-right text-label-3">{i + 1}</span>{l}
          </span>
        ))}
      </pre>
    </div>
  );
}

function replayView(view: RunView, shown: AgentEvent[]): RunView {
  const diag = [...shown].reverse().find((e) => e.type === "diagnosis")?.diagnosis as RunView["record"]["diagnosis"] | undefined;
  const diffEv = [...shown].reverse().find((e) => e.type === "diff");
  return {
    ...view,
    record: { ...view.record, diagnosis: diag || undefined, diff: diffEv ? String(diffEv.diff || "") : "",
              verify: (view.record.verify || []).slice(0, shown.filter((e) => e.type === "verify").length) },
    gate: { ...view.gate, items: view.gate.items.map((g) => ({ ...g, status: "pending" as const, detail: "known at the end of the replay" })) },
  };
}

/** New-file line of the first changed line in `file`'s first hunk (for anchoring the diff view). */
function firstHunkLine(diff: string, file: string): number | undefined {
  const section = diff.split(/^diff --git /m).find((sec) => sec.includes(`+++ b/${file}`));
  const m = section?.match(/^@@ -\d+(?:,\d+)? \+(\d+)/m);
  if (!m || !section) return undefined;
  const body = section.slice(section.indexOf(m[0])).split("\n").slice(1);
  const offset = body.findIndex((l) => l.startsWith("+") || l.startsWith("-"));
  return Number(m[1]) + Math.max(0, offset);
}
