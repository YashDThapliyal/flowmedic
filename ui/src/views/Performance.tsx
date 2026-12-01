// 07 Performance: "How reliable and efficient is it?" Views list | filters | chart tracks over an
// evaluation explorer. Clicking a chart filters the table; rows with a recorded run open a
// read-only replay; "Agent vs. one-shot" rows open the comparison. Every rate shows n and a 95%
// interval, and anything the API cannot supply says "Not loaded".
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Lock } from "lucide-react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, tierName, type Rate, type ResultsData } from "../lib/api";
import { usePlace } from "../lib/layout";
import { useToolbar } from "../lib/toolbar";
import { NotLoaded, Segmented, Skeleton } from "../ui/kit";
import { Pane } from "../ui/Pane";
import { CompareView } from "./performance/CompareView";

export type PerfRow = { case_id: string; design: string; tier: string; split: string; condition: string; condition_label: string;
  model: string; outcome: string; label: string; cost_usd: number; wall_s: number; run_id: string; replay: boolean };
export type Perf = {
  filters: Record<string, string>; options: Record<"split" | "model" | "condition" | "design", string[]>;
  condition_labels: Record<string, string>; runs: number; spend_usd: number; outcomes: Record<string, number>;
  calibration_by_tier: { tier: string; confidence: string; root_cause: Rate }[];
  by_design: { design: string; lines: number | null; fix: Rate; cost_per_case: number }[]; rows: PerfRow[];
};

const VIEWS = [
  { key: "reliability", label: "Reliability" }, { key: "calibration", label: "Calibration" }, { key: "efficiency", label: "Efficiency" },
  { key: "complexity", label: "Design complexity" }, { key: "versus", label: "Agent vs. one-shot" }, { key: "explorer", label: "Evaluation explorer" },
];
const OUTCOME: Record<string, { label: string; color: string }> = {
  fixed: { label: "Fixed", color: "var(--fm-ok)" }, unverified: { label: "Unverified", color: "var(--fm-t3)" },
  invalid_patch: { label: "Invalid patch", color: "var(--fm-warn)" }, escalated: { label: "Escalated", color: "var(--fm-acc)" },
  not_fixed: { label: "Not fixed", color: "var(--fm-bad)" }, no_failure: { label: "No failure", color: "var(--fm-gutter)" },
};
const TIERS = ["normal", "hard", "scale", "e2e", "flow", "escalation", "noisy", "cirfix"];
const pct = (p: number | null | undefined) => (p === null || p === undefined ? "–" : `${Math.round(p * 100)}%`);

export function Performance() {
  usePlace("perf");
  const { view = "reliability", caseId } = useParams();
  const [params, setParams] = useSearchParams();
  const f = { split: params.get("split") || "", model: params.get("model") || "", condition: params.get("condition") || "", design: params.get("design") || "" };
  const [perf, setPerf] = useState<Perf | null>(null);
  const [results, setResults] = useState<ResultsData | null>(null);
  const [error, setError] = useState("");
  const current = caseId ? "versus" : VIEWS.some((v) => v.key === view) ? view : "reliability";
  useToolbar("Performance", caseId ? `Agent vs. one-shot · ${caseId}` : VIEWS.find((v) => v.key === current)?.label);

  useEffect(() => {
    let live = true;
    const q = new URLSearchParams(Object.entries(f).filter(([, v]) => v));
    fetch(`/api/performance?${q}`).then((r) => r.json()).then((d) => { if (live) { setPerf(d); setError(""); } })
      .catch((e: unknown) => { if (live) setError(e instanceof Error ? e.message : String(e)); });
    return () => { live = false; };
  }, [f.split, f.model, f.condition, f.design]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api.results().then(setResults).catch(() => setResults(null)); }, []);

  const set = (k: string, v: string) => { const p = new URLSearchParams(params); if (v) p.set(k, v); else p.delete(k); setParams(p, { replace: true }); };
  return (
    <>
      <Pane id="perf-views" side="left" width={230} min={190} max={320} label="Performance views" className="bg-win px-3 py-4">
        <div className="t-label px-2.5 pb-1.5">Views</div>
        {VIEWS.map((v) => (
          <Link key={v.key} to={`/performance/${v.key}${params.toString() ? `?${params}` : ""}`} aria-current={current === v.key ? "page" : undefined}
                className={`rounded-[6px] px-2.5 py-[7px] text-[14px] text-t1 hover:no-underline ${current === v.key ? "bg-sel font-semibold" : "hover:bg-fill"}`}>
            {v.label}
          </Link>
        ))}
        <div className="t-label px-2.5 pb-1.5 pt-6">Benchmark</div>
        <div className="flex flex-col gap-1.5 px-2.5 text-[13px] text-t2">
          {results ? <>
            <span className="num">{results.totals.runs.toLocaleString()} scored runs</span>
            <span className="num">{Object.keys(results.totals.by_model).length} models · {perf ? perf.options.condition.length : "…"} conditions</span>
            <span className="num">${results.totals.spend_usd.toFixed(2)} total spend</span>
          </> : <NotLoaded />}
        </div>
      </Pane>
      <main aria-label="Performance" className="min-w-0 flex-1 overflow-auto bg-win">
        {caseId ? <CompareView caseId={caseId} /> : (
          <div className="px-11 pb-16 pt-8">
            <h2 className="text-[30px] font-bold tracking-[-0.6px]">{VIEWS.find((v) => v.key === current)?.label}</h2>
            <p className="mt-1 text-[15px] text-t2">{SUBTITLE[current]}</p>
            <Filters f={f} perf={perf} set={set} />
            {error && <p className="mt-6 text-bad">{error}</p>}
            {!perf ? <Skeleton className="mt-8 h-80" /> : (
              <>
                {current === "reliability" && <><Versus results={results} /><Calibration perf={perf} only="high" onPick={(t) => set("tier", t)} /><Outcomes perf={perf} f={f} onPick={(o) => set("outcome", o)} /></>}
                {current === "calibration" && <Calibration perf={perf} onPick={(t) => set("tier", t)} />}
                {current === "efficiency" && <Efficiency results={results} />}
                {current === "complexity" && <Complexity perf={perf} onPick={(d) => set("design", d)} />}
                {current === "versus" && <><Versus results={results} /><PerTier results={results} /></>}
                <Explorer perf={perf} outcome={params.get("outcome") || ""} tier={params.get("tier") || ""} versus={current === "versus"}
                          clear={() => { set("outcome", ""); set("tier", ""); }} full={current === "explorer"} />
              </>
            )}
          </div>
        )}
      </main>
    </>
  );
}

const SUBTITLE: Record<string, string> = {
  reliability: "How often FlowMedic is right, and when it knows it.",
  calibration: "Share of diagnoses that named the right root cause, by stated confidence and tier.",
  efficiency: "Fix rate against cost per case for each setup.",
  complexity: "Fix rate by design, smallest to largest.",
  versus: "The agent against a single large prompt on the same cases. Pick a case to compare the two runs.",
  explorer: "Every scored run. Hidden answers and scoring logs are never shown.",
};

function Filters({ f, perf, set }: { f: Record<string, string>; perf: Perf | null; set: (k: string, v: string) => void }) {
  const sel = (k: "model" | "condition" | "design", label: string) => (
    <label className="relative inline-flex h-[30px] items-center rounded-[7px] border border-btn-b bg-btn px-3 text-[13.5px]">
      <span className="text-t1">{label}: {f[k] ? (k === "condition" ? perf?.condition_labels[f[k]] || f[k] : f[k]) : "All"} ▾</span>
      <select aria-label={label} value={f[k]} onChange={(e) => set(k, e.target.value)} className="absolute inset-0 cursor-pointer opacity-0">
        <option value="">All</option>
        {(perf?.options[k] || []).map((o) => <option key={o} value={o}>{k === "condition" ? perf?.condition_labels[o] || o : o}</option>)}
      </select>
    </label>
  );
  return (
    <div className="mt-5 flex flex-wrap items-center gap-2.5 border-b border-sep pb-5">
      <Segmented label="Split" value={f.split || "all"} onChange={(v) => set("split", v === "all" ? "" : v)}
                 options={[{ value: "all", label: "All splits" }, { value: "test", label: "Test" }, { value: "dev", label: "Dev" }, { value: "cirfix", label: "CirFix" }]} />
      {sel("model", "Model")}{sel("condition", "Condition")}{sel("design", "Design")}
    </div>
  );
}

function Section({ title, meta, children }: { title: string; meta?: ReactNode; children: ReactNode }) {
  return (
    <section className="border-b border-sep py-7">
      <h3 className="flex flex-wrap items-baseline gap-2.5"><span className="t-section text-[18px]">{title}</span>{meta && <span className="text-[13.5px] text-t3">{meta}</span>}</h3>
      <div className="mt-4">{children}</div>
    </section>
  );
}

function Track({ label, sub, rate, value, range, onClick, dashed, interval = false }: {
  label: string; sub?: string; rate?: Rate | null; value?: ReactNode; range?: [number, number] | null; onClick?: () => void; dashed?: boolean; interval?: boolean;
}) {
  const body = (
    <div className="grid grid-cols-[200px_1fr_150px] items-center gap-5 py-1.5">
      <div><div className={`text-[14.5px] ${dashed ? "text-t2" : "text-t1"}`}>{label}</div>{sub && <div className="text-[12.5px] text-t3">{sub}</div>}</div>
      <div className={`relative h-[14px] rounded-[4px] ${dashed ? "border border-dashed border-sep-s" : "bg-fill"}`}>
        {range && <div className="absolute top-0 h-full rounded-[4px] bg-t3" style={{ left: `${range[0] * 100}%`, width: `${Math.max(0.5, (range[1] - range[0]) * 100)}%` }} />}
        {rate && rate.p !== null && !range && !interval && (
          <div className="absolute left-0 top-0 h-full rounded-[4px] bg-sig" style={{ width: `${rate.p * 100}%` }} />
        )}
        {rate && rate.p !== null && interval && !range && (
          <>
            <div className="absolute top-[3px] h-[8px] rounded-[3px] border border-sig" style={{ left: `${rate.lo * 100}%`, width: `${(rate.hi - rate.lo) * 100}%` }} />
            <div className="absolute -top-[3px] h-[20px] w-[2px] bg-sig" style={{ left: `${rate.p * 100}%` }} />
          </>
        )}
      </div>
      <div className="text-right text-[14.5px] num">{dashed ? <NotLoaded /> : value}</div>
    </div>
  );
  return onClick ? <button type="button" onClick={onClick} className="block w-full rounded-[6px] text-left hover:bg-fill">{body}</button> : body;
}

function Axis() {
  return (
    <div className="grid grid-cols-[200px_1fr_150px] gap-5 pt-1 text-[12px] text-t3">
      <span /><span className="flex justify-between num"><span>0%</span><span>25%</span><span>50%</span><span>75%</span><span>100%</span></span><span />
    </div>
  );
}

function Versus({ results }: { results: ResultsData | null }) {
  const scale = results?.tiers.find((t) => t.tier === "scale");
  const agent = scale?.arms.find((a) => a.label === "cheap agent");
  const ctx = scale?.arms.filter((a) => a.label.includes("24k")) || [];
  const lo = ctx.length ? Math.min(...ctx.map((a) => a.fix.p ?? 0)) : null;
  const hi = ctx.length ? Math.max(...ctx.map((a) => a.fix.p ?? 0)) : null;
  const big = (t: ResultsData["tiers"][number]) => t.arms.find((a) => a.label === "big one-shot");
  const cheap = (t: ResultsData["tiers"][number]) => t.arms.find((a) => a.label === "cheap agent");
  const sized = (results?.tiers || []).filter((t) => !t.small_sample && big(t) && cheap(t));
  const ratios = sized.map((t) => big(t)!.cost_per_case / Math.max(1e-9, cheap(t)!.cost_per_case));
  const tied = sized.length > 0 && sized.every((t) => (t.verdict?.p ?? 0) > 0.05);
  return (
    <Section title="Agent vs. one-shot on the largest design" meta="24k-token context limit · fix rate">
      {!results ? <Skeleton className="h-24" /> : !agent ? <NotLoaded /> : (
        <>
          <Track label="Agent" sub={`${agent.model} · reads what it needs`} rate={agent.fix} value={<><b>{pct(agent.fix.p)}</b> <span className="text-t3">n={agent.fix.n}</span></>} />
          {lo !== null && hi !== null ? (
            <Track label="One-shot" sub="range across models" range={[lo, hi]} value={<b>{Math.round(lo * 100)}–{Math.round(hi * 100)}%</b>} />
          ) : <Track label="One-shot" sub="24k context" dashed />}
          <Axis />
          {sized.length > 0 && (
            <p className="mt-3 text-[14px] leading-[1.55] text-t2">
              Without the context limit, the cheap model inside the agent {tied ? "matches" : "is compared with"} the big model's one-shot fix rate
              {tied ? " within error bars on every tier with n ≥ 10" : ""}, at {Math.round(Math.min(...ratios))}–{Math.round(Math.max(...ratios))}× lower cost.{" "}
              <Link to="/performance/efficiency" className="underline">Open Efficiency</Link>
            </p>
          )}
        </>
      )}
    </Section>
  );
}

function Calibration({ perf, only, onPick }: { perf: Perf; only?: "high"; onPick: (tier: string) => void }) {
  const confs = only ? [only] : ["high", "medium", "low"];
  return (
    <Section title={only ? "When FlowMedic says “high confidence”" : "Calibration"} meta="share of diagnoses that were right · 95% Wilson interval">
      {confs.map((c) => (
        <div key={c} className={only ? "" : "mb-4"}>
          {!only && <div className="t-label mb-1">{c[0].toUpperCase() + c.slice(1)} confidence</div>}
          {TIERS.map((t) => {
            const hit = perf.calibration_by_tier.find((x) => x.tier === t && x.confidence === c);
            return hit ? (
              <Track key={t} label={`${tierName(t)} tier`} sub={`n = ${hit.root_cause.n}`} rate={hit.root_cause} interval onClick={() => onPick(t)}
                     value={<><b>{hit.root_cause.k} of {hit.root_cause.n}</b> <span className="text-t3">{Math.round(hit.root_cause.lo * 100)}–{Math.round(hit.root_cause.hi * 100)}%</span></>} />
            ) : only ? <Track key={t} label={`${tierName(t)} tier`} dashed /> : null;
          })}
        </div>
      ))}
    </Section>
  );
}

function Outcomes({ perf, f, onPick }: { perf: Perf; f: Record<string, string>; onPick: (o: string) => void }) {
  const total = perf.runs || 1;
  const keys = Object.keys(perf.outcomes);
  const shown = keys.filter((k) => OUTCOME[k]);
  const other = keys.filter((k) => !OUTCOME[k]).reduce((a, k) => a + perf.outcomes[k], 0);
  return (
    <Section title="How runs ended" meta={`${perf.runs.toLocaleString()} scored runs${f.condition ? "" : ", every model and condition"}${other ? ` · ${other} with other outcomes not shown` : ""}`}>
      <div className="flex h-[30px] overflow-hidden rounded-[6px]" role="group" aria-label="Outcome shares">
        {shown.map((k) => (
          <button key={k} type="button" title={`${OUTCOME[k].label}: ${perf.outcomes[k]}`} onClick={() => onPick(k)}
                  style={{ width: `${(perf.outcomes[k] / total) * 100}%`, background: OUTCOME[k].color }} className="h-full border-r-2 border-win last:border-r-0" />
        ))}
      </div>
      <div className="mt-3 flex flex-wrap gap-x-6 gap-y-1.5 text-[14px]">
        {shown.map((k) => (
          <button key={k} type="button" onClick={() => onPick(k)} className="flex items-center gap-2 hover:underline">
            <span className="size-[9px] rounded-full" style={{ background: OUTCOME[k].color }} />{OUTCOME[k].label} <span className="text-t3 num">{perf.outcomes[k].toLocaleString()}</span>
          </button>
        ))}
      </div>
      {!f.condition && <p className="mt-2 text-[13.5px] text-t2">Pooled across conditions, so this is not the agent’s own fix rate. “Unverified” comes from the no-verify ablation. Choose Condition to isolate the agent.</p>}
    </Section>
  );
}

function Efficiency({ results }: { results: ResultsData | null }) {
  if (!results) return <Skeleton className="mt-8 h-64" />;
  const maxCost = Math.max(...results.tiers.flatMap((t) => t.arms.map((a) => a.cost_per_case)), 1e-6);
  return (
    <Section title="Cost per case and fix rate" meta="test split · bars are cost; numbers are fix rate with n">
      {results.tiers.map((t) => (
        <div key={t.tier} className="mb-4">
          <div className="t-label mb-1">{tierName(t.tier)} tier{t.small_sample ? " · small sample" : ""}</div>
          {t.arms.map((a) => (
            <div key={a.label} className="grid grid-cols-[200px_1fr_150px] items-center gap-5 py-1">
              <span className="text-[14px]">{a.label}</span>
              <div className="relative h-[12px] rounded-[4px] bg-fill"><div className="absolute left-0 top-0 h-full rounded-[4px] bg-sig" style={{ width: `${(a.cost_per_case / maxCost) * 100}%` }} /></div>
              <span className="text-right text-[13.5px] num">${a.cost_per_case.toFixed(3)} · <b>{pct(a.fix.p)}</b> <span className="text-t3">n={a.fix.n}</span></span>
            </div>
          ))}
        </div>
      ))}
    </Section>
  );
}

function Complexity({ perf, onPick }: { perf: Perf; onPick: (d: string) => void }) {
  return (
    <Section title="Fix rate by design" meta="sorted by RTL lines · all runs in scope · 95% interval">
      {perf.by_design.map((d) => (
        <Track key={d.design} label={d.design} sub={d.lines ? `${d.lines.toLocaleString()} lines of RTL` : "external design"} onClick={() => onPick(d.design)}
               rate={d.fix} interval value={<><b>{pct(d.fix.p)}</b> <span className="text-t3">n={d.fix.n}</span></>} />
      ))}
      <Axis />
    </Section>
  );
}

function PerTier({ results }: { results: ResultsData | null }) {
  if (!results) return null;
  return (
    <Section title="Per tier" meta="fix rate · paired exact McNemar test on the same cases">
      {results.tiers.map((t) => {
        const big = t.arms.find((a) => a.label === "big one-shot");
        const cheap = t.arms.find((a) => a.label === "cheap agent");
        return (
          <div key={t.tier} className="grid grid-cols-[200px_1fr_1fr_120px] items-center gap-5 border-b border-sep py-2 text-[14px] last:border-0">
            <span>{tierName(t.tier)}{t.small_sample ? <span className="text-t3"> · small</span> : ""}</span>
            <span>Cheap agent <b className="num">{pct(cheap?.fix.p)}</b> <span className="text-t3 num">n={cheap?.fix.n ?? "–"}</span></span>
            <span>Big one-shot <b className="num">{pct(big?.fix.p)}</b> <span className="text-t3 num">n={big?.fix.n ?? "–"}</span></span>
            <span className="text-right text-t3 num">{t.verdict ? `p = ${t.verdict.p.toFixed(2)}` : "–"}</span>
          </div>
        );
      })}
    </Section>
  );
}

function Explorer({ perf, outcome, tier, versus, clear, full }:
  { perf: Perf; outcome: string; tier: string; versus: boolean; clear: () => void; full: boolean }) {
  const navigate = useNavigate();
  const [limit, setLimit] = useState(full ? 100 : 8);
  const rows = useMemo(() => perf.rows.filter((r) => (!outcome || r.outcome === outcome) && (!tier || r.tier === tier)
    && (!versus || r.condition === "full" || r.condition.startsWith("oneshot"))), [perf.rows, outcome, tier, versus]);
  const shown = rows.slice(0, limit);
  return (
    <section className="pt-7" aria-label="Evaluation explorer">
      <h3 className="flex flex-wrap items-baseline gap-2.5">
        <span className="t-section text-[18px]">Evaluation explorer</span>
        <span className="text-[13.5px] text-t3">{outcome || tier ? <>Filtered to {[outcome && OUTCOME[outcome]?.label, tier && `${tierName(tier)} tier`].filter(Boolean).join(" · ")} · <button type="button" className="text-acc hover:underline" onClick={clear}>Clear</button></>
          : "Click a segment or bar above to filter these rows"}</span>
      </h3>
      <table className="mt-3 w-full text-[14px]">
        <thead>
          <tr className="text-left text-[12.5px] text-t3">
            {["Case", "Design", "Tier", "Condition", "Model", "Outcome", "Cost", "Time", ""].map((h) => <th key={h} className="px-3 pb-2 font-medium">{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {shown.map((r) => (
            <tr key={r.run_id} className="border-t border-sep hover:bg-fill">
              <td className="mono px-3 py-2.5 text-[13px]">{r.case_id}</td>
              <td className="px-3">{r.design}</td><td className="px-3">{tierName(r.tier)}</td><td className="px-3">{r.condition_label}</td>
              <td className="px-3">{r.model.split("/").pop()}</td><td className="px-3">{r.label}</td>
              <td className="px-3 num">${r.cost_usd.toFixed(r.cost_usd < 0.1 ? 3 : 2)}</td><td className="px-3 num">{Math.round(r.wall_s)} s</td>
              <td className="px-3 text-right">
                {versus ? <button type="button" className="text-acc hover:underline" onClick={() => navigate(`/performance/compare/${r.case_id}?model=${encodeURIComponent(r.model)}`)}>Compare</button>
                  : r.replay ? <button type="button" className="inline-flex items-center gap-1 text-acc hover:underline" onClick={() => navigate(`/run/${r.run_id}`)}><Lock size={12} aria-hidden="true" />Open Replay</button>
                  : <span className="text-[12.5px] text-t3">not on disk</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 px-3 text-[13px] text-t3">
        {rows.length > shown.length ? <><button type="button" className="text-acc hover:underline" onClick={() => setLimit((l) => l + 100)}>Show more</button> · {(rows.length - shown.length).toLocaleString()} more rows from results.csv. </> : ""}
        Hidden answers and scoring logs are never shown.
      </p>
    </section>
  );
}
