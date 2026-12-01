// 05 Live: "What is it investigating now?" The focal point is the stage track and the "Now" line.
// Evidence appears as it streams in (newest tinted), with a "Waiting for…" row and the agent's plan
// as a dashed "Plan · not a diagnosis" box. Steer, pause before applying a fix, and Stop sit in one
// slim bar. Layout heights are fixed so nothing jumps as events arrive.
import { useEffect, useState } from "react";
import { Activity, Check, Code2, FileText, Info, MessageSquare, Search, Square } from "lucide-react";
import { api, type Evidence, type RunView } from "../../lib/api";
import { useData } from "../../lib/data";
import { useFeedback } from "../../lib/feedback";
import { clock, currentStage, evidenceSoFar, failedAttempts, nowLine, runStart, STAGES } from "../../lib/live";
import { failureKind } from "../../lib/titles";
import { Button, Dot, EvidenceBadge, Inline } from "../../ui/kit";
import { ConfirmRow, InspectorSection, notVerifiedLine } from "./Inspector";

const TOOL_ICON: Record<string, typeof FileText> = {
  run_sim: FileText, run_lint: FileText, run_synth: FileText, probe_signals: Activity, read_file: Code2, grep_design: Search,
};

function useElapsed(runId: string, running: boolean): number {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!running) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [running]);
  const start = runStart(runId);
  return start ? (now - start.getTime()) / 1000 : 0;
}

export function LiveWorkspace({ view, title }: { view: RunView; evidence: Evidence | null; title: string }) {
  const events = view.events;
  const { stage, attempt } = currentStage(events);
  const stageIdx = STAGES.indexOf(stage);
  const found = evidenceSoFar(events);
  const bounced = failedAttempts(events);
  const steps = view.record.tool_calls?.length || 0;
  const maxSteps = (view.record as { settings?: { max_steps?: number } }).settings?.max_steps;
  const elapsed = useElapsed(view.run_id, true);
  const stage0 = view.record.initial_checks ? failureKind(stageOf(view)) : "Failure";
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1 overflow-auto">
        <header className="border-b border-sep px-11 pb-6 pt-[26px]">
          <div className="flex items-center gap-1.5 text-[12px] text-t3">
            <span>{view.case.design}</span><span aria-hidden="true">·</span><span>{stage0}</span>
            <span aria-hidden="true">·</span><span className="mono">{view.case.case_id}</span>
            <span className="flex-1" />
            <span className="flex items-center gap-1.5 text-[13px] font-medium text-acc"><Dot tone="acc" />Live · <span className="num">{clock(elapsed)}</span></span>
          </div>
          <h2 className="t-headline mt-2"><Inline text={title} /></h2>
          <ol aria-label="Stages" className="mt-4 flex items-center gap-3">
            {STAGES.map((s, i) => (
              <li key={s} className="flex flex-1 items-center gap-2 last:flex-none">
                <span className={`flex items-center gap-1.5 whitespace-nowrap text-[14px] ${i === stageIdx ? "font-semibold text-t1" : i < stageIdx ? "text-t1" : "text-t3"}`}
                      aria-current={i === stageIdx ? "step" : undefined}>
                  {i < stageIdx ? <Check size={14} strokeWidth={2.4} className="text-ok" aria-hidden="true" />
                    : i === stageIdx ? <span className="inline-block size-[11px] rounded-full bg-acc" aria-hidden="true" />
                    : <span className="inline-block size-[11px] rounded-full border-[1.5px] border-t3" aria-hidden="true" />}
                  {s}
                </span>
                {i < STAGES.length - 1 && <span className={`h-px flex-1 ${i < stageIdx ? "bg-ok" : "bg-sep-s"}`} aria-hidden="true" />}
              </li>
            ))}
          </ol>
          <div className="mt-5 flex gap-3">
            <span className="mt-[30px]"><Dot tone="acc" size={10} /></span>
            <div className="min-w-0">
              <div className="text-[12.5px] text-t3">Now · attempt {attempt}{steps ? ` · step ${steps}${maxSteps ? ` of at most ${maxSteps}` : ""}` : ""}</div>
              <div className="t-now mt-1 min-h-[26px]" aria-live="polite">
                {nowLine(events).map((p, i) => (p.code ? <code key={i} className="mono text-[19px]">{p.text}</code> : <span key={i}>{p.text}</span>))}
              </div>
            </div>
          </div>
          {bounced.map((b) => (
            <p key={b.attempt} className="mt-3 flex items-start gap-2 text-[13.5px] text-t2">
              <Info size={14} className="mt-0.5 shrink-0 text-t3" aria-hidden="true" />
              Attempt {b.attempt} failed verification: {b.summary}. FlowMedic reverted it and returned to investigating.
            </p>
          ))}
        </header>
        <section className="px-11 pt-6" aria-label="Evidence so far">
          <h3 className="t-section mb-3 text-[17px]">Evidence so far</h3>
          <ol className="flex flex-col gap-1">
            {found.map((f, i) => {
              const Icon = TOOL_ICON[f.tool] || FileText;
              const newest = !f.pending && i === found.length - 1 - (found.at(-1)?.pending ? 1 : 0);
              return (
                <li key={f.n} className={`flex min-h-[62px] gap-3 rounded-[10px] px-4 py-3 ${newest ? "bg-acc-bg" : ""}`}>
                  <EvidenceBadge n={f.n} size={20} />
                  {f.pending ? (
                    <span className="text-[14.5px] text-t3">Waiting for the {f.tool.replace(/_/g, " ")} result…</span>
                  ) : (
                    <span className="min-w-0">
                      <span className="block text-[14.5px] leading-[1.45]"><Inline text={f.text} /></span>
                      <span className="mt-1 flex items-center gap-1.5 text-[12.5px] text-t3">
                        <Icon size={13} aria-hidden="true" />found at {clock(f.t)}{newest ? " · new" : ""}
                      </span>
                    </span>
                  )}
                </li>
              );
            })}
            {!found.length && <li className="px-4 py-3 text-[14px] text-t3">Nothing yet. The first results arrive once the failure is reproduced.</li>}
          </ol>
          {(view.record.diagnosis || view.record.plan) && (
            <div className="mt-6 rounded-[10px] border border-dashed border-sep-s px-5 py-4">
              <div className="text-[12.5px] font-medium text-t3">{view.record.diagnosis ? "Diagnosis · not yet verified" : "Plan · not a diagnosis"}</div>
              <p className="mt-1 text-[14.5px] leading-[1.5]"><Inline text={view.record.diagnosis?.root_cause?.split(/(?<=\.)\s/)[0] || firstLine(view.record.plan)} /></p>
            </div>
          )}
        </section>
      </div>
      <SteerBar view={view} />
    </div>
  );
}

function stageOf(view: RunView): string {
  const c = view.record.initial_checks;
  if (!c) return "";
  for (const k of ["lint", "sim", "synth"] as const) if (c[k] && !c[k]!.ok) return k;
  return "";
}

function firstLine(plan?: string): string {
  return (plan || "").split("\n").map((l) => l.replace(/^[-*\d.\s]+/, "").trim()).find(Boolean) || "";
}

function SteerBar({ view }: { view: RunView }) {
  const { say } = useFeedback();
  const ctl = (view as RunView & { control?: { stop?: boolean; pause_before_apply?: boolean } }).control;
  const [note, setNote] = useState("");
  const [pause, setPause] = useState(!!ctl?.pause_before_apply);
  const stopped = !!ctl?.stop;
  const send = async (body: { steer?: string; pause_before_apply?: boolean; stop?: boolean }) => {
    try { await api.control(view.run_id, body); } catch (e: unknown) { say({ tone: "bad", body: e instanceof Error ? e.message : String(e) }); }
  };
  return (
    <form className="flex h-[54px] shrink-0 items-center gap-3 border-t border-sep bg-win px-6"
          onSubmit={(e) => { e.preventDefault(); if (note.trim()) { send({ steer: note.trim() }); say({ tone: "acc", body: "Note sent. The agent reads it at its next step." }); setNote(""); } }}>
      <MessageSquare size={15} className="shrink-0 text-t3" aria-hidden="true" />
      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add a note to steer the investigation" aria-label="Steer the investigation"
             maxLength={500} className="h-8 min-w-0 flex-1 bg-transparent text-[14px] outline-none placeholder:text-t3" />
      <label className="flex shrink-0 items-center gap-2 text-[13.5px]">
        <input type="checkbox" checked={pause} onChange={(e) => { setPause(e.target.checked); send({ pause_before_apply: e.target.checked }); }}
               className="size-4 accent-[var(--fm-acc)]" />
        Pause before applying a fix
      </label>
      <Button disabled={stopped} onClick={() => send({ stop: true })}><Square size={11} strokeWidth={2.4} aria-hidden="true" />{stopped ? "Stopping…" : "Stop"}</Button>
    </form>
  );
}

export function LiveInspector({ view }: { view: RunView }) {
  const { health } = useData();
  const init = view.record.initial_checks;
  const sim = init?.sim;
  const g = (k: string) => view.gate.items.find((i) => i.key === k);
  const verify = g("verify");
  const cost = view.record.usage?.cost_usd;
  return (
    <aside aria-label="Review inspector" className="flex h-full min-h-0 flex-col bg-panel">
      <div className="min-h-0 flex-1 overflow-auto px-6 pt-6">
        <InspectorSection label="Checks">
          {!init ? <ConfirmRow mark="pending" title="Lint, simulation and synthesis running" /> : (
            <>
              <ConfirmRow mark={init.lint?.ok ? "ok" : "fail"} title={init.lint?.ok ? "Lint passes" : "Lint fails"} />
              <ConfirmRow mark={sim?.ok ? "ok" : "fail"} title={sim?.ok ? "Simulation passes" : `Simulation: ${init.failed_tests?.length || "some"} test${init.failed_tests?.length === 1 ? "" : "s"} failing`}
                          detail={init.failed_tests?.length ? init.failed_tests.join(", ") : undefined} />
              <ConfirmRow mark={init.synth?.ok ? "ok" : "fail"} title={init.synth?.ok ? "Synthesis passes" : "Synthesis fails"} />
            </>
          )}
        </InspectorSection>
        <InspectorSection label="Confirmed by tools">
          <ConfirmRow mark={g("repro")?.status === "ok" ? "ok" : "pending"} title="Failure reproduced" />
          <ConfirmRow mark={g("tb")?.status === "fail" ? "fail" : "ok"} title="Testbench untouched" />
          <ConfirmRow mark={verify?.status === "ok" ? "ok" : verify?.status === "fail" ? "fail" : "pending"} title="Fix verification"
                      detail={verify?.status === "pending" || !verify ? "Waiting for a repair" : verify.label} />
        </InspectorSection>
        <InspectorSection label="Not verified">
          <p className="text-[13px] leading-[1.6] text-t2">{notVerifiedLine(view.gate.not_verified)}</p>
        </InspectorSection>
        <p className="text-[12.5px] text-t3">
          {[view.record.model, cost !== undefined ? `$${cost.toFixed(2)} so far` : "", health ? `cap $${health.cap_usd.toFixed(2)}` : ""].filter(Boolean).join(" · ")}
        </p>
      </div>
      <div className="border-t border-sep px-6 pb-4 pt-5">
        <Button variant="primary" size="lg" className="w-full" disabled data-testid="approve">Approve Fix</Button>
        <div className="mt-2.5 grid grid-cols-2 gap-2.5"><Button size="lg" disabled>Reject…</Button><Button size="lg" disabled>Escalate…</Button></div>
        <div className="mt-3 text-center text-[12px] text-t3">Approval unlocks once a repair is verified.</div>
      </div>
    </aside>
  );
}
