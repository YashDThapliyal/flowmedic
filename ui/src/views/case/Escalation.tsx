// 06 Escalation: "What decision is needed from me?" The question is the headline. Why FlowMedic
// stopped, what's established (the evidence), and three ways forward: decide and rerun with a note,
// hand off (assign), or waive. Nothing here changes the design; every action goes to the audit log.
import { useEffect, useState } from "react";
import { User } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { api, triageApi, type Evidence, type RunView, type TriageState } from "../../lib/api";
import { useData } from "../../lib/data";
import { useFeedback } from "../../lib/feedback";
import { failureKind } from "../../lib/titles";
import { Button, Dot, EvidenceBadge, Inline, Unavailable } from "../../ui/kit";
import { Popover } from "../../ui/Popover";
import type { EvidenceActions } from "./EvidenceList";
import { ConfirmRow, InspectorSection } from "./Inspector";

/** The decision as a question, from the escalation kind the agent chose (and the failing test). */
export function escalationQuestion(view: RunView): string {
  const test = view.first_failure?.test;
  const kind = view.record.diagnosis?.escalation || view.escalation;
  if (kind === "testbench_bug") return test ? `Is the testbench's expectation in ${test} wrong?` : "Is the testbench's expectation wrong?";
  if (kind === "flaky_test") return test ? `Is ${test} failing for a reason outside the design?` : "Is this test failing for a reason outside the design?";
  if (kind === "ambiguous_spec") return `What should ${view.case.design || "the design"} do here? The design files don't say.`;
  return "This case needs a person to decide how to proceed.";
}

const field = "w-full rounded-[6px] border border-btn-b bg-btn p-2 text-[13px] text-t1";

export function Escalation({ view, evidence, actions }: { view: RunView; evidence: Evidence | null; actions: EvidenceActions }) {
  const navigate = useNavigate();
  const { say } = useFeedback();
  const { refresh, health } = useData();
  const caseId = view.case.case_id;
  const all = (evidence?.items || []).filter((i) => i.kind !== "repair");
  const [more, setMore] = useState(false);
  const items = more ? all : all.slice(0, 3);
  const triage = async (action: "assign" | "waive", value: string) => {
    try {
      await triageApi.act(action, [caseId], value);
      say(action === "assign" ? { tone: "acc", body: <>Assigned <b>{caseId}</b> to {value}.</> } : { tone: "muted", body: <>Waived <b>{caseId}</b>: {value}</> });
      refresh();
    } catch (e: unknown) { say({ tone: "bad", body: e instanceof Error ? e.message : String(e) }); }
  };
  const rerun = async (note: string) => {
    try {
      const { run_id } = await api.startLive(caseId, "dev", note);
      say({ tone: "acc", body: <>Started a live run on <b>{caseId}</b> with your note.</> });
      refresh();
      navigate(`/run/${run_id}`);
    } catch (e: unknown) { say({ tone: "bad", body: e instanceof Error ? e.message : String(e) }); }
  };
  const why = [evidence?.headline, evidence?.explanation].filter(Boolean).join(" ");
  const capped = !!health && health.spend_usd >= health.cap_usd;
  return (
    <div className="max-w-[1000px] pb-16">
      <header className="px-11 pt-[30px]">
        <div className="flex items-center gap-1.5 text-[12px] text-t3">
          <span>{view.case.design}</span><span aria-hidden="true">·</span><span>{failureKind(stageOf(view))}</span>
          <span aria-hidden="true">·</span><span className="mono">{caseId}</span>
        </div>
        <div className="mt-3 flex items-center gap-1.5 text-[13px] font-semibold text-warn"><Dot tone="warn" />Decision needed</div>
        <h2 className="t-headline mt-1.5">{escalationQuestion(view)}</h2>
        <p className="mt-3 text-[15px] leading-[1.6] text-t2">
          {view.record.diff ? "" : "FlowMedic stopped before changing anything. "}<Inline text={why} />
        </p>
      </header>
      <section className="px-11 pt-8" aria-label="What's established">
        <h3 className="t-section mb-3 text-[17px]">What’s established</h3>
        <ol className="flex flex-col gap-4">
          {items.map((it) => (
            <li key={it.n} className="flex gap-3">
              <EvidenceBadge n={it.n} size={20} />
              <div className="min-w-0">
                <div className="text-[14.5px] leading-[1.45]"><Inline text={it.text} /></div>
                <div className="mt-1 text-[13px]">
                  {it.log ? <button type="button" className="text-acc hover:underline" onClick={() => actions.openLog(it.log!, it.log_line)}>{it.log}{it.log_line ? `, line ${it.log_line}` : ""}</button>
                    : it.kind === "waveform" || it.signal ? <button type="button" className="text-acc hover:underline" onClick={() => actions.openWaveform(it)}>Waveform</button>
                    : it.file ? <button type="button" className="text-acc hover:underline" onClick={() => actions.openSource(it.file!, it.line)}>{it.file.split("/").pop()}{it.line ? `:${it.line}` : ""}</button>
                    : <span className="text-t3">from the agent's diagnosis</span>}
                </div>
              </div>
            </li>
          ))}
        </ol>
        {all.length > 3 && (
          <button type="button" onClick={() => setMore((m) => !m)} className="mt-3 text-[13px] text-acc hover:underline">
            {more ? "Show less" : `Show ${all.length - 3} more`}
          </button>
        )}
      </section>
      <section className="px-11 pt-9" aria-label="How to proceed">
        <h3 className="t-section mb-3 text-[17px]">How to proceed</h3>
        <div className="grid grid-cols-3 gap-3">
          <Card title="Decide and rerun" body="Answer the question, then start a new run and steer it with your note.">
            <NoteAction label="Start Run with Note…" verb="Start run" placeholder="Your answer, e.g. the testbench is right; fix the RTL." primary disabled={capped} onConfirm={rerun} />
          </Card>
          <Card title="Hand off" body={`Assign to the owner of ${view.case.design || "this design"} with the evidence attached.`}>
            <NoteAction label="Assign…" icon verb="Assign" placeholder="Name" onConfirm={(v) => triage("assign", v)} />
          </Card>
          <Card title="Waive" body="Record that this behavior is intended. The case closes.">
            <NoteAction label="Waive…" verb="Waive" placeholder="Why this behavior is intended" onConfirm={(v) => triage("waive", v)} />
          </Card>
        </div>
      </section>
    </div>
  );
}

function stageOf(view: RunView): string {
  const c = view.record.initial_checks;
  for (const k of ["lint", "sim", "synth"] as const) if (c?.[k] && !c[k]!.ok) return k;
  return "";
}

function Card({ title, body, children }: { title: string; body: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col rounded-[10px] border border-sep px-5 py-4">
      <div className="text-[15px] font-semibold">{title}</div>
      <p className="mt-1 flex-1 text-[13.5px] leading-[1.5] text-t2">{body}</p>
      <div className="mt-3">{children}</div>
    </div>
  );
}

function NoteAction({ label, verb, placeholder, onConfirm, primary = false, icon = false, disabled = false }:
  { label: string; verb: string; placeholder: string; onConfirm: (v: string) => void; primary?: boolean; icon?: boolean; disabled?: boolean }) {
  const [v, setV] = useState("");
  return (
    <Popover align="start" width={320} trigger={(open, toggle) => (
      <Button variant={primary ? "primary" : "secondary"} disabled={disabled} aria-expanded={open} onClick={toggle}>
        {icon && <User size={13} aria-hidden="true" />}{label}
      </Button>
    )}>
      {(close) => (
        <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); if (v.trim()) { onConfirm(v.trim()); close(); } }}>
          <textarea autoFocus rows={3} maxLength={500} value={v} onChange={(e) => setV(e.target.value)} placeholder={placeholder} className={field} />
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="plain" onClick={close}>Cancel</Button>
            <button type="submit" disabled={!v.trim()} className="h-6 rounded-[6px] bg-acc-strong px-2.5 text-[12px] font-semibold text-acc-fg disabled:bg-fill2 disabled:text-t3">{verb}</button>
          </div>
        </form>
      )}
    </Popover>
  );
}

export function EscalationInspector({ view, evidence }: { view: RunView; evidence: Evidence | null }) {
  const { health, refresh } = useData();
  const { say } = useFeedback();
  const [triage, setTriage] = useState<TriageState | null>(null);
  const [graph, setGraph] = useState<"loading" | "ok" | "error">("loading");
  const [graphMsg, setGraphMsg] = useState("");
  const [nonce, setNonce] = useState(0);
  const caseId = view.case.case_id;
  useEffect(() => { triageApi.get(caseId).then(setTriage).catch(() => setTriage(null)); }, [caseId, nonce]);
  useEffect(() => {
    let live = true;
    setGraph("loading");
    api.graph(view.run_id).then((g) => { if (live) { setGraph(g.nodes?.length ? "ok" : "error"); setGraphMsg(g.nodes?.length ? `${g.nodes.length} signals traced` : ""); } })
      .catch((e: unknown) => { if (live) { setGraph("error"); setGraphMsg(e instanceof Error ? e.message : String(e)); } });
    return () => { live = false; };
  }, [view.run_id, nonce]);
  const g = (k: string) => view.gate.items.find((i) => i.key === k);
  const diag = view.record.diagnosis;
  const me = health?.user || "engineer";
  const signal = evidence?.path.divergence?.signal || view.first_failure?.signal || "";
  const assignMe = async () => {
    try {
      await triageApi.act("assign", [caseId], me);
      say({ tone: "acc", body: <>Assigned <b>{caseId}</b> to {me}.</> });
      setNonce((n) => n + 1);
      refresh();
    } catch (e: unknown) { say({ tone: "bad", body: e instanceof Error ? e.message : String(e) }); }
  };
  return (
    <aside aria-label="Review inspector" className="flex h-full min-h-0 flex-col bg-panel">
      <div className="min-h-0 flex-1 overflow-auto px-6 pt-6">
        <InspectorSection label="Confirmed by tools">
          <ConfirmRow mark={g("repro")?.status === "ok" ? "ok" : "pending"} title="Failure reproduced"
                      detail={view.first_failure ? `${view.first_failure.test} failed before any change` : undefined} />
          <ConfirmRow mark={g("tb")?.status === "fail" ? "fail" : "ok"} title="Testbench untouched" />
        </InspectorSection>
        {diag && (
          <InspectorSection label="Agent believes">
            <p className="text-[14px] leading-[1.5]"><Inline text={evidence?.headline || diag.root_cause || ""} /></p>
            <p className="mt-1.5 text-[12.5px] text-t3">Confidence <b className="font-semibold text-t1">{(diag.confidence || "unknown").replace(/^./, (c) => c.toUpperCase())}</b>
              {view.record.diff ? " · a prediction, not a check" : " · no repair proposed"}</p>
          </InspectorSection>
        )}
        <InspectorSection label="Design graph">
          {graph === "loading" ? <div className="skeleton h-12" />
            : graph === "ok" ? <p className="text-[13px] text-t2">Driver graph: {graphMsg}.</p>
            : <Unavailable title="Driver graph unavailable." onRetry={() => setNonce((n) => n + 1)}
                           body={health?.docker === false ? <>Start Docker to trace {signal ? <span className="mono">{signal}</span> : "the failing signal"}. Evidence, source and logs work offline.</> : graphMsg || "The design graph could not be built for this case."} />}
        </InspectorSection>
        <InspectorSection label="Ownership">
          <p className="text-[14px]">
            {triage?.owner ? `Assigned to ${triage.owner}` : "Unassigned"} · {triage?.comments.length || 0} comment{triage?.comments.length === 1 ? "" : "s"}
            {triage?.waived ? ` · waived: ${triage.waived}` : ""}
          </p>
        </InspectorSection>
      </div>
      <div className="border-t border-sep px-6 pb-4 pt-5">
        <Button size="lg" className="w-full" disabled={triage?.owner === me} onClick={assignMe}>
          {triage?.owner === me ? "Assigned to you" : "Assign to Me"}
        </Button>
      </div>
    </aside>
  );
}
