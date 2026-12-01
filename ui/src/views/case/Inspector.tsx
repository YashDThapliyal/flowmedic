// Review inspector (DESIGN_SPEC "Inspector"): Confirmed by tools · Agent believes · Not verified ·
// Approving · Run details, then Approve Fix / Reject… / Escalate…. Approve follows the API's
// can_approve and nothing else; the reason is written under it when it is disabled.
import { useEffect, useState, type ReactNode } from "react";
import { Check, ChevronRight, Circle, Info, X } from "lucide-react";
import { api, type RunView } from "../../lib/api";
import { useData } from "../../lib/data";
import { useFeedback } from "../../lib/feedback";
import { Button, Inline, Kbd } from "../../ui/kit";
import { Popover } from "../../ui/Popover";

type Mark = "ok" | "fail" | "pending";

export function ConfirmRow({ mark, title, detail }: { mark: Mark; title: ReactNode; detail?: ReactNode }) {
  return (
    <div className="flex gap-2.5 py-[5px]">
      <span className="mt-[2px] w-4 shrink-0">
        {mark === "ok" ? <Check size={15} strokeWidth={2.4} className="text-ok" aria-label="Confirmed" />
          : mark === "fail" ? <X size={15} strokeWidth={2.4} className="text-bad" aria-label="Failed" />
          : <Circle size={7} fill="currentColor" className="ml-1 mt-1 text-t3" aria-label="Pending" />}
      </span>
      <div className="min-w-0">
        <div className="text-[14px] leading-snug text-t1">{title}</div>
        {detail && <div className="mt-0.5 text-[12.5px] leading-snug text-t3">{detail}</div>}
      </div>
    </div>
  );
}

export function InspectorSection({ label, children }: { label: string; children: ReactNode }) {
  return <section className="mb-5"><h3 className="t-label mb-1.5">{label}</h3>{children}</section>;
}

const mark = (status: string | undefined): Mark => (status === "ok" ? "ok" : status === "fail" ? "fail" : "pending");

/** "Timing (no STA run)" → "timing": the quiet one-line Not-verified list. */
export function notVerifiedLine(items: string[]): string {
  return items.map((t) => t.replace(/\s*\(.*$/, "").trim()).map((t, i) => (i === 0 || /^[A-Z]{2}/.test(t) ? t : t.charAt(0).toLowerCase() + t.slice(1))).join(" · ");
}

export function confirmedRows(view: RunView): ReactNode[] {
  const g = (k: string) => view.gate.items.find((i) => i.key === k);
  const ff = view.first_failure;
  const fin = view.record.final_checks;
  const repro = g("repro");
  const verify = g("verify");
  const regression = g("regression");
  const tb = g("tb");
  const rows: ReactNode[] = [];
  rows.push(<ConfirmRow key="repro" mark={mark(repro?.status)} title={repro?.status === "ok" ? "Failure reproduced" : repro?.label || "Reproduction"}
    detail={ff ? `${ff.test} failed before any change` : repro?.status === "pending" ? "Not run yet" : undefined} />);
  if (verify) {
    const seeds = verify.label.replace(/^Fix (verified|passes|failed verification)\s*/, "").replace(/^on /, "").replace(/^\((.*)\)$/, "$1");
    rows.push(<ConfirmRow key="verify" mark={verify.status === "ok" && fin?.ok ? "ok" : mark(verify.status)}
      title={verify.status === "ok" ? "Fix passes all checks" : verify.status === "pending" ? "Fix verification" : "Fix failed verification"}
      detail={verify.status === "pending" ? "Waiting for a repair" : `Lint, simulation, synthesis${seeds ? ` · ${seeds}` : ""}`} />);
  }
  if (regression) {
    const m = regression.label.match(/(\d+) newly passing, (\d+) newly failing/);
    rows.push(<ConfirmRow key="reg" mark={mark(regression.status)} title={regression.status === "ok" ? "No new failures" : "New failures"}
      detail={m ? `${m[1]} test${m[1] === "1" ? "" : "s"} newly passing · ${m[2]} newly failing` : regression.label} />);
  }
  if (tb) rows.push(<ConfirmRow key="tb" mark={mark(tb.status)} title={tb.label} detail={tb.status === "ok" ? "No edits under tb/" : "The fix tried to edit the testbench"} />);
  return rows;
}

function approveReason(view: RunView): string {
  if (!view.live) return "Replays are read-only. Approval needs a live run.";
  if (!view.awaiting_review) return "Approval unlocks once a repair is verified.";
  return view.gate.approve_reason || "";
}

export function RunDetails({ view, onTimeline }: { view: RunView; onTimeline?: () => void }) {
  const [open, setOpen] = useState(false);
  const r = view.record;
  const u = r.usage || {};
  const docs = view.consulted?.docs.length || 0;
  const past = view.consulted?.past_fixes.length || 0;
  const tokens = (u.input_tokens || 0) + (u.output_tokens || 0);
  const summary = [r.model, r.wall_s ? `${Math.round(r.wall_s)} s` : "", u.cost_usd !== undefined ? `$${u.cost_usd.toFixed(2)}` : ""].filter(Boolean).join(" · ");
  return (
    <div>
      <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="flex items-center gap-1.5 text-[13px] text-t1">
        <ChevronRight size={13} className={`text-t3 transition-transform ${open ? "rotate-90" : ""}`} aria-hidden="true" />
        Run details {!open && <span className="text-t3">{summary}</span>}
      </button>
      {open && (
        <dl className="ml-5 mt-2 grid grid-cols-[96px_1fr] gap-y-1 text-[12.5px]">
          <dt className="text-t3">Model</dt><dd>{r.model || "—"}</dd>
          <dt className="text-t3">Duration</dt><dd className="num">{r.wall_s ? `${Math.round(r.wall_s)} s` : "—"}</dd>
          <dt className="text-t3">Tool calls</dt><dd className="num">{r.tool_calls?.length ?? "—"}</dd>
          <dt className="text-t3">Attempts</dt><dd className="num">{r.attempts ?? 1}</dd>
          <dt className="text-t3">Retrieval</dt><dd>{[docs && "docs", past && "past fixes"].filter(Boolean).join(", ") || "none"}</dd>
          <dt className="text-t3">Tokens</dt><dd className="num">{tokens ? tokens.toLocaleString() : "—"}</dd>
          <dt className="text-t3">Cost</dt><dd className="num">{u.cost_usd !== undefined ? `$${u.cost_usd.toFixed(u.cost_usd < 0.1 ? 3 : 2)}` : "—"}</dd>
          {onTimeline && <><dt /><dd><button type="button" onClick={onTimeline} className="text-acc hover:underline">Agent timeline</button></dd></>}
        </dl>
      )}
    </div>
  );
}

export function ReviewInspector({ view, headline, onTimeline, onDecided }: { view: RunView; headline?: string; onTimeline: () => void; onDecided: () => void }) {
  const diag = view.record.diagnosis;
  const branch = view.record.verify?.at(-1)?.branch || `flowmedic/fix-${view.case.case_id}`;
  const cal = view.calibration;
  return (
    <aside aria-label="Review inspector" className="flex h-full min-h-0 flex-col bg-panel">
      <div className="min-h-0 flex-1 overflow-auto px-6 pt-6">
        <InspectorSection label="Confirmed by tools">{confirmedRows(view)}</InspectorSection>
        {diag && (
          <InspectorSection label="Agent believes">
            <p className="text-[14px] leading-[1.5] text-t1"><Inline text={headline || believes(diag.root_cause)} /></p>
            <p className="mt-1.5 text-[12.5px] text-t3">
              Confidence <b className="font-semibold text-t1">{cap(diag.confidence || "unknown")}</b> · a prediction, not a check
            </p>
            {cal && cal.n > 0 && (
              <p className="mt-1 text-[12px] text-t3">At this confidence on the {cal.tier} tier: right {cal.k} of {cal.n} times.</p>
            )}
          </InspectorSection>
        )}
        <InspectorSection label="Not verified">
          <p className="text-[13px] leading-[1.6] text-t2">{notVerifiedLine(view.gate.not_verified)}</p>
        </InspectorSection>
        {view.record.diff && (
          <InspectorSection label="Approving">
            <p className="text-[13px] leading-[1.55] text-t2">
              Records your decision and keeps the fix on <span className="mono text-t1">{branch}</span>. Nothing is merged.
            </p>
          </InspectorSection>
        )}
        <div className="mb-6"><RunDetails view={view} onTimeline={onTimeline} /></div>
      </div>
      <DecisionFooter view={view} onDecided={onDecided} />
    </aside>
  );
}

function believes(rootCause?: string): string {
  const text = (rootCause || "").replace(/\s+/g, " ").trim();
  const m = text.match(/^.*?[.!?](?=\s+[A-Z`(]|$)/);
  return m ? m[0] : text;
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function DecisionFooter({ view, onDecided }: { view: RunView; onDecided: () => void }) {
  const { refresh } = useData();
  const { say } = useFeedback();
  const [busy, setBusy] = useState(false);
  const can = view.gate.can_approve && view.live && view.awaiting_review;
  const caseId = view.case.case_id;
  const branch = view.record.verify?.at(-1)?.branch || `flowmedic/fix-${caseId}`;
  const decide = async (decision: "approve" | "reject" | "escalate", note = "") => {
    setBusy(true);
    try {
      await api.review(view.run_id, decision, note);
      say(decision === "approve"
        ? { tone: "ok", body: <>Approved <b>{caseId}</b>. Its fix is on <span className="mono">{branch}</span>.</> }
        : decision === "reject" ? { tone: "muted", body: <>Rejected <b>{caseId}</b>. Its fix branch was deleted.</> }
        : { tone: "warn", body: <>Escalated <b>{caseId}</b>. It is in Needs input.</> });
      refresh();
      onDecided();
    } catch (e: unknown) {
      say({ tone: "bad", body: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest?.("input, textarea")) return;
      if (e.metaKey && e.key === "Enter" && can && !busy) { e.preventDefault(); decide("approve"); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  const reason = can ? "" : approveReason(view);
  const decidable = view.live && view.awaiting_review;
  return (
    <div className="border-t border-sep px-6 pb-4 pt-5">
      <Button variant="primary" size="lg" className="w-full" disabled={!can || busy} data-testid="approve" onClick={() => decide("approve")}>
        Approve Fix
      </Button>
      <div className="mt-2.5 grid grid-cols-2 gap-2.5">
        <NoteButton label="Reject…" verb="Reject" disabled={!decidable || busy} onConfirm={(n) => decide("reject", n)}
                    help="Records your decision and deletes the fix branch." />
        <NoteButton label="Escalate…" verb="Escalate" disabled={!decidable || busy} onConfirm={(n) => decide("escalate", n)}
                    help="Moves the case to Needs input for a person to decide." />
      </div>
      <div className="mt-3 text-center text-[12px] text-t3" aria-live="polite">
        {reason || <><Kbd>⌘↩</Kbd> approve · decisions are recorded in Audit</>}
      </div>
    </div>
  );
}

function NoteButton({ label, verb, disabled, onConfirm, help }: { label: string; verb: string; disabled: boolean; onConfirm: (note: string) => void; help: string }) {
  const [note, setNote] = useState("");
  return (
    <Popover align="end" width={300} trigger={(open, toggle) => (
      <Button size="lg" className="w-full" disabled={disabled} aria-expanded={open} onClick={toggle}>{label}</Button>
    )}>
      {(close) => (
        <div className="flex flex-col gap-2 text-[12.5px]">
          <div className="flex items-start gap-1.5 text-t2"><Info size={13} className="mt-0.5 shrink-0" aria-hidden="true" />{help}</div>
          <textarea autoFocus rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)"
                    className="rounded-[6px] border border-btn-b bg-btn p-2 text-[13px] text-t1" />
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="plain" onClick={close}>Cancel</Button>
            <Button size="sm" variant="primary" onClick={() => { onConfirm(note); close(); }}>{verb}</Button>
          </div>
        </div>
      )}
    </Popover>
  );
}
