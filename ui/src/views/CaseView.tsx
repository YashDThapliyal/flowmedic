// One case: compact queue | workspace | review inspector. The workspace follows the run's state
// (live → 05, decision needed → 06) and the selected tab (evidence → 02, waveform/source → 03,
// diff → 04). All of it reads and writes the one shared selection (lib/selection.ts).
import { useEffect, useMemo } from "react";
import { CheckCircle2, Info, Lock, Play } from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import { api, type EvidenceItem, type RunView } from "../lib/api";
import { useRegisterCaseIndex } from "../lib/caseIndex";
import { useData } from "../lib/data";
import { useFeedback } from "../lib/feedback";
import { useLayout, usePlace } from "../lib/layout";
import { useOrigin } from "../lib/origin";
import { evidencePatch, TABS, useSelection, type Tab } from "../lib/selection";
import { statusOf } from "../lib/status";
import { failureKind } from "../lib/titles";
import { useToolbar } from "../lib/toolbar";
import { Button, Empty, IconButton, Inline, Segmented, Skeleton } from "../ui/kit";
import { Pane } from "../ui/Pane";
import { EvidenceList, type EvidenceActions } from "./case/EvidenceList";
import { GraphTab } from "./case/GraphTab";
import { ReviewInspector } from "./case/Inspector";
import { InvestigationPath } from "./case/InvestigationPath";
import { LogsTab } from "./case/LogsTab";
import { useCase } from "./case/useCase";
import { WaveSource } from "./case/WaveSource";
import { Repair } from "./case/Repair";
import { LiveInspector, LiveWorkspace } from "./case/Live";
import { Escalation, EscalationInspector } from "./case/Escalation";
import { CompactQueue } from "./queue/CompactQueue";
import { useIndexFor } from "./case/useIndex";

export function isEscalation(view: RunView): boolean {
  return !view.live && (view.record.diagnosis?.action === "escalate" || view.record.outcome === "escalated" || view.engineer?.decision === "escalate");
}

export function CaseView() {
  usePlace("case");
  const { runId = "" } = useParams();
  const navigate = useNavigate();
  const { rows, health } = useData();
  const { panels, set: setPanels } = useLayout();
  const { view, evidence, error, reload } = useCase(runId);
  const [sel, setSel] = useSelection();
  const [origin, retryOrigin] = useOrigin(runId, evidence?.path.divergence, health?.docker ?? null);
  const row = rows?.find((r) => r.run_id === runId) || rows?.find((r) => r.case_id === view?.case.case_id);
  const title = (row?.run_id === runId ? row?.title : "") || evidence?.title || row?.title || view?.case.case_id || "";
  const live = !!view?.live && !view.awaiting_review && !view.record.outcome;      // running now (not waiting, not finished)
  const escalation = !!view && isEscalation(view);
  const index = useIndexFor(runId, view?.case.case_id || "", (file) => setSel({ tab: "source", file, line: null }, { push: true }),
    (sig) => setSel({ tab: "waveform", sig }, { push: true }));
  useRegisterCaseIndex(index);

  const subtitle = live ? "Live run" : escalation ? "Needs your input" : sel.tab === "waveform" || sel.tab === "source" ? "Waveform and source"
    : sel.tab === "diff" ? view?.case.case_id || "" : view?.case.design || "";
  useToolbar(sel.tab === "diff" && !live && !escalation ? "Review repair" : title.replace(/`/g, ""), subtitle, true);

  // keep a live run's view fresh while it streams; the stream closes when the run is done
  useEffect(() => {
    if (!view?.live) return;
    const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/stream`);
    let t: number | undefined;
    const bump = () => { window.clearTimeout(t); t = window.setTimeout(reload, 400); };
    es.onmessage = bump;
    let awaiting: boolean | null = null;        // the server repeats its state every 0.5 s; reload only on a change
    es.addEventListener("state", (e) => {
      const next = Boolean((JSON.parse((e as MessageEvent).data) as { awaiting_review?: boolean }).awaiting_review);
      if (awaiting !== null && next !== awaiting) bump();
      awaiting = next;
    });
    return () => { es.close(); window.clearTimeout(t); };
  }, [view?.live, runId, reload]);

  // selected the divergence before the trace finished: move the cycle to the first wrong value
  const div = evidence?.path.divergence;
  useEffect(() => {
    if (div && origin.status === "found" && sel.ev === div.n && sel.cyc === div.checked_at) setSel({ cyc: origin.cycle ?? null });
  }, [origin.status, origin.cycle, sel.ev, sel.cyc, div?.n, div?.checked_at]); // eslint-disable-line react-hooks/exhaustive-deps

  const items = evidence?.items || [];
  const selectItem = (item: EvidenceItem) => setSel(evidencePatch(item, origin.status === "found" ? origin.cycle : null), { push: true });
  const actions: EvidenceActions = {
    select: selectItem,
    openWaveform: (item) => { setSel({ ...evidencePatch(item, origin.status === "found" ? origin.cycle : null), tab: "waveform" }, { push: true }); setPanels({ focus: true }); },
    openSource: (file, line) => setSel({ tab: "source", file, line: line ?? null }, { push: true }),
    openLog: (name, line) => setSel({ tab: "logs", log: name, lline: line ?? null }, { push: true }),
    openDiff: () => { setSel({ tab: "diff" }, { push: true }); setPanels({ queue: false }); },
    openGraph: () => setSel({ tab: "graph" }, { push: true }),
  };
  const setTab = (tab: Tab) => {
    if (tab === "diff") actions.openDiff();
    else if (tab === "waveform" || tab === "source") { setSel({ tab }, { push: true }); setPanels({ focus: true }); }
    else setSel({ tab }, { push: true });
  };

  const queueRows = useMemo(() => rows, [rows]);
  const showQueue = panels.queue && !panels.focus;

  if (error) return <div className="flex-1"><Empty title="This run could not load" body={error} action={<Button onClick={() => navigate("/")}>Back to Review</Button>} /></div>;

  let workspace;
  if (!view) workspace = <div className="px-12 pt-10"><Skeleton className="mb-3 h-3 w-64" /><Skeleton className="mb-6 h-8 w-3/4" /><Skeleton className="h-64 w-full" /></div>;
  else if (live) workspace = <LiveWorkspace view={view} evidence={evidence} title={title} />;
  else if (escalation && (sel.tab === "evidence")) workspace = <Escalation view={view} evidence={evidence} actions={actions} />;
  else if (sel.tab === "waveform" || sel.tab === "source") {
    workspace = <WaveSource view={view} evidence={evidence} origin={origin} retryOrigin={retryOrigin} sel={sel} setSel={setSel} docker={health?.docker ?? null} />;
  } else if (sel.tab === "diff") workspace = <Repair view={view} evidence={evidence} onSelect={selectItem} selected={sel.ev} />;
  else {
    workspace = (
      <div className="pb-16">
        <ReplayBanner view={view} />
        <header className="border-b border-sep px-11 pb-6 pt-[26px]">
          <div className="flex items-center gap-1.5 text-[12px] text-t3">
            <span>{view.case.design}</span><span aria-hidden="true">·</span><span>{failureKind(row?.stage || "")}</span>
            <span aria-hidden="true">·</span><span className="mono">{view.case.case_id}</span>
          </div>
          <h2 className="t-headline mt-2.5"><Inline text={evidence?.headline || title} /></h2>
          <StatusLine view={view} />
          {evidence && (
            <div className="mt-4">
              <InvestigationPath path={evidence.path} origin={origin} selected={sel.ev}
                                 onSelect={(n) => { const it = items.find((i) => i.n === n); if (it) selectItem(it); }} />
            </div>
          )}
        </header>
        <section className="px-11 pt-5">
          <div className="mb-3 flex items-center gap-4">
            <h3 className="t-section text-[17px]">{TABS.find((t) => t.value === sel.tab)?.label}</h3>
            <span className="flex-1" />
            <Segmented label="Case views" value={sel.tab} options={TABS} onChange={setTab} />
          </div>
          {sel.tab === "evidence" && (evidence ? <EvidenceList view={view} items={items} selected={sel.ev} origin={origin} docker={health?.docker ?? null} actions={actions} />
            : <Skeleton className="h-48" />)}
          {sel.tab === "graph" && (
            <div className="h-[560px] overflow-hidden rounded-[8px] border border-sep">
              <GraphTab runId={runId} onCite={(file, line) => actions.openSource(file, line)} onWave={(sig) => { setSel({ tab: "waveform", sig }, { push: true }); setPanels({ focus: true }); }} />
            </div>
          )}
          {sel.tab === "logs" && <LogsTab view={view} log={sel.log} line={sel.lline} onOpen={(name, line) => setSel({ log: name, lline: line ?? null }, { push: true })} />}
        </section>
      </div>
    );
  }

  return (
    <>
      {showQueue && (
        <Pane id="queue-compact" side="left" width={270} min={220} max={420} label="Failure queue" className="bg-win">
          <CompactQueue rows={queueRows} current={view?.case.case_id || row?.case_id || ""} />
        </Pane>
      )}
      <main aria-label="Workspace" className="min-w-0 flex-1 overflow-auto bg-win">{workspace}</main>
      {view && panels.inspector && (panels.focus ? <InspectorRail view={view} onExpand={() => setPanels({ focus: false })} /> : (
        <Pane id="inspector" side="right" width={300} min={260} max={440} label="Review inspector">
          {live ? <LiveInspector view={view} /> : escalation ? <EscalationInspector view={view} evidence={evidence} /> :
            <ReviewInspector view={view} headline={evidence?.headline} onTimeline={() => setSel({ tab: "logs", log: "" }, { push: true })} onDecided={reload} />}
        </Pane>
      ))}
    </>
  );
}

function StatusLine({ view }: { view: RunView }) {
  const verify = view.gate.items.find((i) => i.key === "verify");
  const engineer = view.engineer?.decision;
  return (
    <div className="mt-2.5 flex items-center gap-4 text-[13.5px]">
      {verify && verify.status !== "pending" && (
        <span className={`inline-flex items-center gap-1.5 font-medium ${verify.status === "ok" ? "text-ok" : "text-bad"}`}>
          <CheckCircle2 size={14} strokeWidth={2.2} aria-hidden="true" />{verify.label}
        </span>
      )}
      {view.awaiting_review && <span className="text-t2">Awaiting your review</span>}
      {engineer === "approve" && <span className="text-ok">Approved by you</span>}
      {engineer === "reject" && <span className="text-t2">Rejected by you</span>}
    </div>
  );
}

function ReplayBanner({ view }: { view: RunView }) {
  const navigate = useNavigate();
  const { say } = useFeedback();
  const { health, refresh } = useData();
  if (view.live) return null;
  const when = view.replay_recorded ? new Date(view.replay_recorded).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "";
  const capped = !!health && health.spend_usd >= health.cap_usd;
  const start = async () => {
    try {
      const { run_id } = await api.startLive(view.case.case_id, "dev");
      refresh();
      navigate(`/run/${run_id}`);
    } catch (e: unknown) {
      say({ tone: "bad", body: e instanceof Error ? e.message : String(e) });
    }
  };
  return (
    <div role="note" data-testid="replay-banner" className="flex items-center gap-2 border-b border-sep bg-panel px-11 py-2.5 text-[13px]">
      <Lock size={13} strokeWidth={2} className="text-t3" aria-hidden="true" />
      <b className="font-semibold">Recorded replay</b>
      <span className="text-t3">· {when ? `${when} · ` : ""}read-only</span>
      <span className="flex-1" />
      <Button size="sm" disabled={capped} title={capped ? "Spend cap reached" : "Starts a live run on the cheap model; it waits for your review"} onClick={start}>
        <Play size={11} strokeWidth={2.2} aria-hidden="true" />Start Live Run…
      </Button>
    </div>
  );
}

function InspectorRail({ view, onExpand }: { view: RunView; onExpand: () => void }) {
  const ok = view.gate.items.find((i) => i.key === "verify")?.status === "ok";
  return (
    <aside aria-label="Review inspector (collapsed)" className="flex w-[44px] shrink-0 flex-col items-center gap-2 border-l border-sep bg-panel pt-3">
      <IconButton label={ok ? "Fix verified · show inspector" : "Show inspector"} onClick={onExpand}>
        <CheckCircle2 size={16} strokeWidth={2} className={ok ? "text-ok" : "text-t3"} aria-hidden="true" />
      </IconButton>
      <IconButton label="Show inspector" onClick={onExpand}><Info size={16} strokeWidth={1.8} aria-hidden="true" /></IconButton>
    </aside>
  );
}

export { statusOf };
