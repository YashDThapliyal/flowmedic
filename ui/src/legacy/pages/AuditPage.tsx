// Audit (13B): what the tool may touch (data scope), which models it used and what they cost, and
// every engineer action with who and when (approvals, rejections, steering, triage).
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { triageApi, type Audit } from "../lib/api";
import { ErrorState, Skeleton } from "../components/ui";

const when = (ts: number) => new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const ACTION: Record<string, string> = {
  approve: "Approved", reject: "Rejected", escalate: "Escalated", start: "Started a live run", stop: "Stopped",
  steer: "Steered", pause: "Paused", control: "Sent a control", assign: "Assigned", duplicate: "Marked duplicate", waive: "Waived",
  unwaive: "Reopened", comment: "Commented", rebin: "Moved to bin",
};

export function AuditPage() {
  const [audit, setAudit] = useState<Audit | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { triageApi.audit().then(setAudit).catch((e) => setError(String(e.message || e))); }, []);
  if (error) return <ErrorState title="The audit log could not load" body={error} />;
  if (!audit) return <div className="p-8"><Skeleton className="h-96" /></div>;
  const spend = Object.entries(audit.spend_by_model).sort((a, b) => b[1] - a[1]);
  return (
    <div className="h-full overflow-auto" tabIndex={0} aria-label="Audit">
      <div className="mx-auto flex max-w-[1040px] flex-col gap-10 px-8 py-8">
        <header className="flex flex-col gap-1">
          <h1 className="t-title">Audit</h1>
          <p className="text-label-2">What FlowMedic may touch, which models it used, and who did what.</p>
        </header>
        <section aria-labelledby="scope-h" className="flex flex-col gap-2">
          <h2 id="scope-h" className="t-section">Data scope</h2>
          <ul className="flex list-disc flex-col gap-1 pl-5 text-label-2">{audit.scope.map((s) => <li key={s}>{s}</li>)}</ul>
        </section>
        <section aria-labelledby="models-h" className="flex flex-col gap-2">
          <h2 id="models-h" className="t-section">Models</h2>
          <table className="w-full max-w-xl border-collapse text-left">
            <thead><tr className="t-caption border-b border-sep text-label-2"><th className="py-2 pr-4 font-normal">Model</th><th className="py-2 text-right font-normal">Spend on scored runs</th></tr></thead>
            <tbody>{spend.map(([m, c]) => (
              <tr key={m} className="border-b border-sep"><td className="mono py-2 pr-4 text-[12px]">{m}</td><td className="tnum py-2 text-right">${c.toFixed(2)}</td></tr>
            ))}</tbody>
          </table>
        </section>
        <section aria-labelledby="log-h" className="flex flex-col gap-2">
          <h2 id="log-h" className="t-section">Actions ({audit.entries.length} most recent)</h2>
          {audit.entries.length === 0 ? <p className="text-label-2">No engineer actions yet.</p> : (
            <table className="w-full border-collapse text-left" data-testid="audit-log">
              <thead><tr className="t-caption border-b border-sep text-label-2">
                <th className="py-2 pr-4 font-normal">When</th><th className="py-2 pr-4 font-normal">Who</th>
                <th className="py-2 pr-4 font-normal">Action</th><th className="py-2 pr-4 font-normal">Case</th><th className="py-2 font-normal">Detail</th>
              </tr></thead>
              <tbody>{audit.entries.map((e, i) => (
                <tr key={i} className="border-b border-sep">
                  <td className="t-caption tnum py-1.5 pr-4 text-label-2">{when(e.ts)}</td>
                  <td className="py-1.5 pr-4">{e.actor}</td>
                  <td className="py-1.5 pr-4">{ACTION[e.action] || e.action}</td>
                  <td className="py-1.5 pr-4">{e.run_id ? <Link to={`/run/${e.run_id}`} className="mono text-[12px] text-label underline-offset-2 hover:underline">{e.case_id || e.run_id}</Link>
                    : <span className="mono text-[12px]">{e.case_id}</span>}</td>
                  <td className="t-caption max-w-[360px] truncate py-1.5 text-label-2" title={JSON.stringify(e.detail)}>
                    {String((e.detail as { value?: string; note?: string; model?: string }).value ?? (e.detail as { note?: string }).note ?? (e.detail as { model?: string }).model ?? "")}
                  </td>
                </tr>
              ))}</tbody>
            </table>
          )}
        </section>
      </div>
    </div>
  );
}
