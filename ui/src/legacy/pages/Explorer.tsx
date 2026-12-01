// Benchmark explorer: cases (rows, grouped by tier and design) x conditions (columns). Each cell is
// an outcome label (glyph + text, never color alone) that opens that run's replay. Never answers.
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Check, CircleSlash, Flag, Search, X, AlertTriangle } from "lucide-react";
import { ErrorState, Skeleton } from "../components/ui";
import { tierName } from "../lib/api";

type Cell = { label: string; run_id: string };
type Row = { case_id: string; tier: string; design: string; cells: Record<string, Cell> };
type Data = { columns: { key: string; label: string }[]; rows: Row[] };

export const OUTCOMES: Record<string, { icon: typeof Check; tone: string; short: string }> = {
  fixed: { icon: Check, tone: "text-ok", short: "Fixed" },
  "escalated correctly": { icon: Flag, tone: "text-ok", short: "Escalated" },
  "root cause only": { icon: Search, tone: "text-warn", short: "Cause only" },
  "false fix": { icon: AlertTriangle, tone: "text-err", short: "False fix" },
  "missed escalation": { icon: CircleSlash, tone: "text-err", short: "Missed esc." },
  failed: { icon: X, tone: "text-err", short: "Failed" },
};

export function Explorer() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [q, setQ] = useSearchParams();
  const tier = q.get("tier") || "all";
  const setTier = (t: string) => { const n = new URLSearchParams(q); if (t === "all") n.delete("tier"); else n.set("tier", t); setQ(n, { replace: true }); };
  useEffect(() => { fetch("/api/explorer").then((r) => r.json()).then(setData).catch((e) => setError(String(e))); }, []);
  // arriving with ?tier=… (e.g. from the CirFix section): bring the explorer into view
  useEffect(() => { if (data && q.get("tier")) document.getElementById("explorer-h")?.scrollIntoView(); }, [data]); // eslint-disable-line react-hooks/exhaustive-deps
  const tiers = useMemo(() => Array.from(new Set((data?.rows || []).map((r) => r.tier))), [data]);
  const rows = useMemo(() => (data?.rows || []).filter((r) => tier === "all" || r.tier === tier), [data, tier]);
  // only the conditions that ran on the cases in view
  const columns = useMemo(() => (data?.columns || []).filter((c) => rows.some((r) => r.cells[c.key])), [data, rows]);
  if (error) return <ErrorState title="The explorer could not load" body={error} />;
  if (!data) return <Skeleton className="h-96" />;
  let lastGroup = "";
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2" role="radiogroup" aria-label="Tier">
        {["all", ...tiers].map((t) => (
          <button key={t} type="button" role="radio" aria-checked={tier === t} onClick={() => setTier(t)}
                  className={`h-7 rounded-[6px] px-3 ${tier === t ? "bg-fill font-semibold text-label" : "text-label-2 hover:text-label"}`}>{t === "all" ? "All" : tierName(t)}</button>
        ))}
        <span className="t-caption ml-2 text-label-2">{rows.length} cases</span>
      </div>
      <ul className="t-caption flex flex-wrap gap-4 text-label-2" aria-label="Legend">
        {Object.entries(OUTCOMES).map(([k, o]) => <li key={k} className="flex items-center gap-1.5"><o.icon size={14} className={o.tone} aria-hidden="true" />{k}</li>)}
      </ul>
      <div className="-mx-8 overflow-auto border-y border-sep" tabIndex={0} aria-label="Outcome matrix">
        <table className="w-full border-collapse text-left">
          <thead className="sticky top-0 z-10 bg-bg-3">
            <tr className="t-caption text-label-2">
              <th className="py-2 pl-8 pr-3 font-normal">Case</th>
              {columns.map((c) => <th key={c.key} className="px-2 py-2 font-normal">{c.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const group = `${tierName(r.tier)} · ${r.design}`;
              const header = group !== lastGroup;
              lastGroup = group;
              return [
                header && (
                  <tr key={`${group}-h`} className="border-t border-sep bg-bg-3">
                    <th colSpan={columns.length + 1} className="t-eyebrow py-1.5 pl-8 pr-3">{group}</th>
                  </tr>
                ),
                <tr key={r.case_id} className="border-t border-sep">
                  <td className="mono py-1.5 pl-8 pr-3 text-[12px]"><Link to={`/compare/${r.case_id}`} className="text-label hover:text-accent">{r.case_id}</Link></td>
                  {columns.map((c) => {
                    const cell = r.cells[c.key];
                    if (!cell) return <td key={c.key} className="px-2 py-1.5 text-label-3">–</td>;
                    const o = OUTCOMES[cell.label] || { icon: X, tone: "text-label-2", short: cell.label };
                    return (
                      <td key={c.key} className="px-2 py-1">
                        <Link to={`/run/${cell.run_id}`} className="inline-flex h-7 items-center gap-1.5 rounded-[6px] px-1.5 text-label hover:bg-bg-2"
                              data-testid="explorer-cell" title={cell.label === "false fix" ? "False fix: open to see which hidden test categories caught it" : undefined} aria-label={`${o.short}: ${r.case_id}, ${c.label} (${cell.label}). Open replay`}>
                          {cell.label === "fixed"
                            ? <><o.icon size={16} className="text-label-3" aria-hidden="true" /><span className="sr-only">{o.short}</span></>
                            : <><o.icon size={16} className={o.tone} aria-hidden="true" /><span className="t-caption">{o.short}</span></>}
                        </Link>
                      </td>
                    );
                  })}
                </tr>,
              ];
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
