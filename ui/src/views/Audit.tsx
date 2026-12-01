// Audit: every engineer action (start, steer, stop, review, triage) with who and when, spend by
// model, and what the UI may and may not see.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { triageApi, type Audit as AuditData } from "../lib/api";
import { usePlace } from "../lib/layout";
import { useToolbar } from "../lib/toolbar";
import { Empty, Skeleton } from "../ui/kit";

const ACTION: Record<string, string> = {
  start: "Started a live run", control: "Steered a live run", approve: "Approved a fix", reject: "Rejected a fix", escalate: "Escalated",
  assign: "Assigned", duplicate: "Marked duplicate", waive: "Waived", unwaive: "Unwaived", comment: "Commented", rebin: "Regrouped",
};

export function Audit() {
  usePlace("perf");
  useToolbar("Audit");
  const [data, setData] = useState<AuditData | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { triageApi.audit().then(setData).catch((e: unknown) => setError(String(e))); }, []);
  return (
    <main aria-label="Audit" className="min-w-0 flex-1 overflow-auto bg-win">
      <div className="max-w-[1100px] px-11 pb-16 pt-8">
        <h2 className="text-[30px] font-bold tracking-[-0.6px]">Audit</h2>
        <p className="mt-1 text-[15px] text-t2">Every decision and action, with who and when. Newest first.</p>
        {error && <p className="mt-6 text-bad">{error}</p>}
        {!data ? <Skeleton className="mt-8 h-64" /> : (
          <>
            {data.entries.length === 0 ? <Empty title="No actions yet" body="Approvals, rejections, escalations, live runs and triage show up here." /> : (
              <table className="mt-6 w-full text-[14px]">
                <thead><tr className="text-left text-[12.5px] text-t3">{["When", "Who", "Action", "Case", "Detail"].map((h) => <th key={h} className="pb-2 pr-4 font-medium">{h}</th>)}</tr></thead>
                <tbody>
                  {data.entries.map((e, i) => (
                    <tr key={i} className="border-t border-sep align-top">
                      <td className="py-2.5 pr-4 text-t2 num">{new Date(e.ts * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</td>
                      <td className="pr-4">{e.actor}</td>
                      <td className="pr-4">{ACTION[e.action] || e.action}</td>
                      <td className="mono pr-4 text-[13px]">{e.run_id ? <Link to={`/run/${e.run_id}`}>{e.case_id || e.run_id}</Link> : e.case_id}</td>
                      <td className="text-t2">{detail(e.detail)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <section className="mt-10 grid grid-cols-2 gap-10">
              <div>
                <h3 className="t-section mb-2 text-[17px]">Benchmark spend by model</h3>
                {Object.entries(data.spend_by_model).map(([m, v]) => (
                  <div key={m} className="flex justify-between border-b border-sep py-2 text-[14px]"><span>{m}</span><span className="num">${v.toFixed(2)}</span></div>
                ))}
              </div>
              <div>
                <h3 className="t-section mb-2 text-[17px]">Scope</h3>
                <ul className="flex flex-col gap-2 text-[13.5px] leading-[1.5] text-t2">{data.scope.map((s) => <li key={s}>{s}</li>)}</ul>
              </div>
            </section>
          </>
        )}
      </div>
    </main>
  );
}

function detail(d: Record<string, unknown>): string {
  const parts = [d.value, d.note, d.model, d.steer, d.stop ? "stop" : "", d.pause_before_apply !== undefined ? `pause before apply: ${d.pause_before_apply ? "on" : "off"}` : ""]
    .filter((x) => x !== undefined && x !== null && x !== "").map(String);
  return parts.join(" · ");
}
