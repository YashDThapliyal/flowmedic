// Right inspector: diagnosis (confidence as a word plus its measured calibration with n), the
// proposed fix, the review gate, the never-empty "Not verified" list, and the actions.
import { useEffect, useState } from "react";
import { Check, CircleDashed, Info, X } from "lucide-react";
import { api, type GateItem, type RunView } from "../lib/api";
import { approveState } from "../lib/gate";
import { Button, Inline, headline } from "./ui";
import { TriagePanel } from "./TriagePanel";

type Props = {
  view: RunView;
  replay: boolean;
  onCite: (file: string, line?: number) => void;
  onDecide: (d: "approve" | "reject" | "escalate") => void;
};

function cap(s: string) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : s; }

function GateGlyph({ status }: { status: GateItem["status"] }) {
  if (status === "ok") return <Check size={16} className="mt-px shrink-0 text-ok" aria-label="passed" />;
  if (status === "fail") return <X size={16} className="mt-px shrink-0 text-err" aria-label="failed" />;
  if (status === "pending") return <CircleDashed size={16} className="mt-px shrink-0 text-label-3" aria-label="pending" />;
  return <Info size={16} className="mt-px shrink-0 text-label-2" aria-label="information" />;
}

export function Inspector({ view, replay, onCite, onDecide }: Props) {
  const d = view.record.diagnosis || {};
  const [head, rest] = d.root_cause ? headline(d.root_cause) : ["", ""];
  const diff = view.record.diff || "";
  const diffLines = diff.split("\n").filter((l) => /^[+-](?![+-])/.test(l));
  const decision = approveState({ replay, awaitingReview: view.awaiting_review, items: view.gate.items });
  const [cells, setCells] = useState<{ before: number | null; after: number | null } | null>(null);
  const [cellsBusy, setCellsBusy] = useState(false);
  const cal = view.calibration;
  const rejected = (view.record.verify || []).filter((v) => v.ok === false && !v.skipped).length;

  useEffect(() => { setCells(null); }, [view.run_id]);

  return (
    <div className="flex h-full flex-col">
    <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-auto p-5" tabIndex={0} aria-label="Diagnosis and review">
      <section aria-labelledby="diag-h" className="flex flex-col gap-2.5">
        <span className="t-eyebrow">Diagnosis</span>
        {d.root_cause ? (
          <>
            <h2 id="diag-h" className="t-section"><Inline text={head} /></h2>
            {rest && <p className="t-readable text-label-2"><Inline text={rest} /></p>}
            {d.file && (
              <button type="button" onClick={() => onCite(d.file!, d.line)} className="mono w-fit text-[12px] text-accent hover:underline">
                {d.file}{d.line ? `:${d.line}` : ""}
              </button>
            )}
            {!!d.evidence?.length && (
              <ul className="flex flex-wrap gap-1.5" aria-label="Evidence">
                {d.evidence.slice(0, 6).map((e, i) => (
                  <li key={i} className="t-caption max-w-full truncate rounded-[6px] bg-fill px-2 py-1" title={e.replace(/`/g, "")}><Inline text={e} /></li>
                ))}
              </ul>
            )}
            {view.consulted && <ConsultedPanel c={view.consulted} />}
            <p className="t-caption text-label-2">
              Confidence <strong className="font-semibold text-label">{cap(d.confidence || "unknown")}</strong>
              {cal && cal.n > 0 ? ` · right ${cal.k} of ${cal.n} times at this confidence on the ${cal.tier} tier` : " · no calibration data for this tier yet"}
            </p>
            {rejected > 0 && <p className="t-caption text-label-2">{rejected} earlier fix{rejected > 1 ? "es" : ""} rejected by the checks before this one.</p>}
          </>
        ) : (
          <p id="diag-h" className="text-label-2">No diagnosis yet.</p>
        )}
      </section>

      {view.false_fix && (
        <section aria-labelledby="ff-h" className="flex flex-col gap-1.5 border-t border-sep pt-4" data-testid="false-fix">
          <span id="ff-h" className="t-eyebrow text-err">False fix</span>
          <p className="t-readable">
            {view.false_fix.escalation_case
              ? "The right action was to escalate; any applied patch counts as a false fix."
              : "The patch passed the visible checks but failed the hidden regression suite."}
          </p>
          {view.false_fix.visible_passed.length > 0 && (
            <p className="t-caption text-label-2">Visible tests it passed: <span className="mono">{view.false_fix.visible_passed.join(", ")}</span></p>
          )}
          {view.false_fix.hidden_failed.length > 0 && (
            <p className="t-caption text-label-2">
              Caught by hidden test categories: <span className="mono text-err">{view.false_fix.hidden_failed.join(", ")}</span>
            </p>
          )}
          <p className="t-caption text-label-3">Hidden tests run only in offline scoring; their code and values are never shown.</p>
        </section>
      )}

      {diffLines.length > 0 && (
        <section className="flex flex-col gap-2 border-t border-sep pt-4">
          <span className="t-eyebrow">Proposed fix · {diffLines.length} changed line{diffLines.length === 1 ? "" : "s"}</span>
          <pre className="mono overflow-x-auto rounded-[8px] border border-sep bg-bg-3 py-2 text-[11px] leading-[18px]">
            {diffLines.slice(0, 14).map((l, i) => (
              <span key={i} className={`block px-2.5 ${l.startsWith("+") ? "bg-ok-tint text-ok" : "bg-err-tint text-err"}`}>{l}</span>
            ))}
            {diffLines.length > 14 && <span className="block px-2.5 text-label-2">… {diffLines.length - 14} more in the Diff tab</span>}
          </pre>
        </section>
      )}

      <section aria-labelledby="gate-h" className="flex flex-col gap-2.5 border-t border-sep pt-4">
        <span id="gate-h" className="t-eyebrow">Review gate</span>
        <ul className="flex flex-col gap-2">
          {view.gate.items.map((g) => (
            <li key={g.key} className="flex items-start gap-2">
              <GateGlyph status={g.status} />
              <div className="flex min-w-0 flex-col gap-px">
                <span>{g.key === "cells" && cells ? cellText(cells) : g.label}</span>
                {g.key === "cells" && !cells ? (
                  <button type="button" disabled={cellsBusy} className="t-caption mt-0.5 inline-flex h-6 w-fit items-center rounded-[6px] border border-sep px-2 text-label hover:bg-bg-2 disabled:text-label-3"
                          onClick={() => { setCellsBusy(true); api.cells(view.run_id).then(setCells).finally(() => setCellsBusy(false)); }}>
                    {cellsBusy ? "Running Yosys…" : "Compute (runs synthesis twice)"}
                  </button>
                ) : g.detail ? <span className="t-caption break-words text-label-2">{g.detail}</span> : null}
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="nv-h" className="flex flex-col gap-1.5 border-t border-sep pt-4">
        <span id="nv-h" className="t-eyebrow">Not verified</span>
        <ul className="t-caption flex list-disc flex-col gap-0.5 pl-4 text-label-2">
          {view.gate.not_verified.map((n) => <li key={n}>{n}</li>)}
        </ul>
      </section>

      <TriagePanel view={view} />

    </div>
      <div className="flex shrink-0 flex-col gap-2 border-t border-sep bg-bg px-5 py-3" role="group" aria-label="Decision">
        <div className="flex flex-wrap justify-end gap-2">
          <Button size="lg" disabled={replay || !view.awaiting_review} onClick={() => onDecide("escalate")} aria-keyshortcuts="e">Escalate</Button>
          <Button size="lg" disabled={replay || !view.awaiting_review} onClick={() => onDecide("reject")} aria-keyshortcuts="r">Reject</Button>
          <Button size="lg" variant="primary" disabled={!decision.canApprove} aria-describedby="approve-why" aria-keyshortcuts="a"
                  onClick={() => onDecide("approve")} data-testid="approve">
            Approve → create branch
          </Button>
        </div>
        <p id="approve-why" className="t-caption text-right text-label-2">{decision.canApprove ? "Approving keeps the verified fix branch." : decision.reason}</p>
      </div>
    </div>
  );
}

function cellText(c: { before: number | null; after: number | null }): string {
  if (c.before === null) return "Yosys cell count unavailable (synthesis did not report one)";
  if (c.after === null) return `Yosys cells: ${c.before} before the fix (no verified fix to compare)`;
  const delta = c.after - c.before;
  return `Yosys cells ${delta >= 0 ? "+" : ""}${delta} (${c.before} → ${c.after}; cell count, not area or timing)`;
}

/** What the agent consulted: docs, past fixes and graph queries; collapsed by default. */
function ConsultedPanel({ c }: { c: NonNullable<RunView["consulted"]> }) {
  const total = c.docs.length + c.past_fixes.length + c.graph.length;
  if (!total) return null;
  const cited = [...c.docs, ...c.past_fixes, ...c.graph].filter((x) => x.cited).length;
  const Cited = ({ on }: { on: boolean }) => on ? <span className="t-caption shrink-0 text-accent">cited</span> : null;
  return (
    <details className="group" data-testid="consulted">
      <summary className="t-caption cursor-pointer list-none text-label-2 hover:text-label">
        <span aria-hidden="true" className="mr-1 inline-block transition-transform group-open:rotate-90">›</span>
        What the agent consulted · {c.docs.length} docs, {c.past_fixes.length} past fixes, {c.graph.length} graph queries{cited ? ` · ${cited} cited` : ""}
      </summary>
      <div className="mt-2 flex flex-col gap-3 pl-3">
        {c.docs.length > 0 && (
          <ul className="flex flex-col gap-1.5" aria-label="Docs retrieved">
            {c.docs.map((d) => (
              <li key={d.title} className="flex flex-col">
                <span className="flex items-baseline gap-2"><span className="mono truncate text-[12px]">{d.title}</span>
                  {d.score !== null && <span className="t-caption tnum text-label-3">{d.score.toFixed(2)}</span>}<Cited on={d.cited} /></span>
                {d.snippet && <span className="t-caption line-clamp-2 text-label-2"><Inline text={d.snippet} /></span>}
              </li>
            ))}
          </ul>
        )}
        {c.past_fixes.length > 0 && (
          <ul className="flex flex-col gap-1" aria-label="Past fixes recalled">
            {c.past_fixes.map((f, i) => (
              <li key={f.case_id || i} className="t-caption flex items-baseline gap-2">
                {f.case_id ? <span className="mono">{f.case_id}</span> : <span className="text-label-2">{f.summary || "past fix"}</span>}
                <span className="text-label-3">{f.cited ? "" : "recalled, not used"}</span><Cited on={f.cited} />
              </li>
            ))}
          </ul>
        )}
        {c.graph.length > 0 && (
          <ul className="flex flex-col gap-1" aria-label="Graph queries">
            {c.graph.map((g, i) => (
              <li key={i} className="t-caption flex items-baseline gap-2"><span className="text-label-2">{g.kind} of</span>
                <span className="mono">{g.signal}</span><Cited on={g.cited} /></li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}
