// System map page (13D): FlowMedic's own machinery during a run. Pick a run (the rv32_soc demo by
// default); a replay animates in sync with its events, a live run follows its event stream.
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Pause, Play, RotateCcw } from "lucide-react";
import { api, type AgentEvent, type RunView } from "../lib/api";
import { SystemMap } from "../components/SystemMap";
import { Button, ErrorState, Skeleton } from "../components/ui";

const DEFAULT_RUN = "rv32_soc_bug_014-20261124-074806-c1a2";

export function System() {
  const { runId = DEFAULT_RUN } = useParams();
  const [view, setView] = useState<RunView | null>(null);
  const [error, setError] = useState("");
  const [live, setLive] = useState<AgentEvent[]>([]);
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    setView(null); setLive([]);
    api.run(runId).then((v) => { setView(v); setStep(v.live ? 0 : (v.events || []).length); }).catch((e) => setError(String(e.message || e)));
  }, [runId]);
  useEffect(() => {                                     // live: follow the run's event stream
    if (!view?.live) return;
    const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/stream`);
    es.onmessage = (m) => setLive((prev) => [...prev, JSON.parse(m.data) as AgentEvent]);
    return () => es.close();
  }, [view?.live, runId]);

  const all = view?.live ? live : view?.events || [];
  useEffect(() => {                                     // replay: one event every 350 ms
    if (!playing) return;
    if (step >= all.length) { setPlaying(false); return; }
    const t = setTimeout(() => setStep(step + 1), 350);
    return () => clearTimeout(t);
  }, [playing, step, all.length]);
  const shown = useMemo(() => (view?.live ? all : all.slice(0, step)), [all, step, view?.live]);
  const last = shown[shown.length - 1];

  if (error) return <ErrorState title="The system map could not load" body={error} />;
  return (
    <div className="h-full overflow-auto" tabIndex={0} aria-label="System map">
      <div className="mx-auto flex max-w-[1040px] flex-col gap-6 px-8 py-8">
        <header className="flex flex-wrap items-end gap-4">
          <div className="flex flex-col gap-1">
            <h1 className="t-title">System map</h1>
            <p className="text-label-2">
              Which part of FlowMedic each step uses, for {view ? <Link to={`/run/${runId}`} className="mono text-label hover:underline">{view.case.case_id}</Link> : "…"}
              {view?.live ? " (live)" : " (replay)"}. Counts and time accumulate as the run goes.
            </p>
          </div>
          <div className="flex-1" />
          {view && !view.live && (
            <div className="flex items-center gap-1" aria-label="Replay controls">
              <span className="t-caption tnum mr-2 text-label-2">event {step} of {all.length}</span>
              <Button variant="ghost" aria-label="Restart" onClick={() => { setStep(0); setPlaying(true); }}><RotateCcw size={20} strokeWidth={1.5} aria-hidden="true" /></Button>
              <Button variant="ghost" aria-label={playing ? "Pause" : "Play"} data-testid="map-play"
                      onClick={() => { if (step >= all.length) setStep(0); setPlaying(!playing); }}>
                {playing ? <Pause size={20} strokeWidth={1.5} aria-hidden="true" /> : <Play size={20} strokeWidth={1.5} aria-hidden="true" />}
              </Button>
            </div>
          )}
        </header>
        {view ? <SystemMap events={shown} /> : <Skeleton className="h-96" />}
        {view && !view.live && (
          <input type="range" min={0} max={all.length} value={step} aria-label="Replay position"
                 onChange={(e) => { setPlaying(false); setStep(Number(e.target.value)); }} className="w-full accent-[var(--accent)]" />
        )}
        <p className="t-caption text-label-2" aria-live="polite">
          {last ? `Now: ${last.type.replace(/_/g, " ")}${last.tool ? ` (${String(last.tool)})` : last.node ? ` (${String(last.node)})` : ""}.` : "Press play to replay the run."}
          {" "}Gray boxes are people and storage. Times are wall-clock from the event log.
        </p>
      </div>
    </div>
  );
}
