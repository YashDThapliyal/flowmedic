// Compare one-shot and agent on the same case: what each saw (context), its diagnosis and diff,
// how verification went (visible and hidden tests), and what it cost. Outcome labels only.
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ErrorState, Select, Skeleton, Tag } from "../components/ui";

type Side = {
  run_id: string; condition: string; model: string; outcome: string; reason: string; label: string | null;
  diagnosis: { root_cause?: string; file?: string; line?: number; confidence?: string } | null; diff: string | null;
  visible_fix: string | null; hidden_pass: string | null; tokens_in: number; tokens_out: number; cached: number;
  cost_usd: number; wall_s: number;
  context: { files: string[]; left_out: string[]; budget_tokens: number | null; recorded: boolean } | null;
  steps: { tool: string; summary: string }[];
};
type Data = { case_id: string; model: string; models: string[]; sides: Record<string, Side>; case: { tier?: string; design?: string } };

const TITLES: Record<string, string> = { oneshot: "One-shot, whole design", oneshot_ctx: "One-shot, 24k-token context", full: "Agent" };
const LABEL_TONE: Record<string, "ok" | "warn" | "err" | "neutral"> = {
  fixed: "ok", "escalated correctly": "ok", "root cause only": "warn", "false fix": "err", "missed escalation": "err", failed: "err" };

export function Compare() {
  const { caseId = "" } = useParams();
  const [q, setQ] = useSearchParams();
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const model = q.get("model") || "";
  useEffect(() => {
    setData(null);
    fetch(`/api/compare/${encodeURIComponent(caseId)}${model ? `?model=${encodeURIComponent(model)}` : ""}`)
      .then(async (r) => { const d = await r.json(); if (!r.ok) throw new Error(d.detail || d.error); setData(d); })
      .catch((e) => setError(String(e.message || e)));
  }, [caseId, model]);
  if (error) return <ErrorState title="Comparison unavailable" body={error} />;
  if (!data) return <div className="p-8"><Skeleton className="h-96" /></div>;
  const order = ["oneshot", "oneshot_ctx", "full"].filter((k) => data.sides[k]);
  return (
    <div className="h-full overflow-auto" tabIndex={0} aria-label="Comparison">
      <div className="mx-auto flex max-w-[1280px] flex-col gap-6 px-8 py-8">
        <header className="flex flex-wrap items-end gap-4">
          <div className="flex flex-col gap-1">
            <nav aria-label="Breadcrumb" className="t-caption flex gap-1.5 text-label-2"><Link to="/" className="hover:text-label">Queue</Link><span aria-hidden="true" className="text-label-3">/</span><span>Compare</span></nav>
            <h1 className="t-title">{data.case.design} · {caseId}</h1>
            <p className="text-label-2">One-shot against the agent on the same case{data.case.tier ? `, ${data.case.tier} tier` : ""}.</p>
          </div>
          <div className="flex-1" />
          <label className="flex items-center gap-2 text-label-2">Model
            <Select value={data.model} onChange={(e) => { q.set("model", e.target.value); setQ(q); }}>
              {data.models.map((m) => <option key={m}>{m}</option>)}
            </Select>
          </label>
        </header>
        {!order.length && <p className="text-label-2">No one-shot or agent runs for this case and model.</p>}
        <div className="grid gap-x-6 gap-y-3" style={{ gridTemplateColumns: `repeat(${order.length}, minmax(0, 1fr))` }}>
          {order.map((k) => <Column key={k} title={TITLES[k]} s={data.sides[k]} />)}
        </div>
      </div>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return <section className="flex flex-col gap-1.5 border-t border-sep pt-3"><h3 className="t-eyebrow">{label}</h3>{children}</section>;
}

function Column({ title, s }: { title: string; s: Side }) {
  const diffLines = (s.diff || "").split("\n").filter((l) => /^[+-](?![+-])/.test(l));
  return (
    <article className="row-span-8 grid min-w-0 grid-cols-1 grid-rows-subgrid gap-y-3" aria-label={title}>
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="t-section">{title}</h2>
        {s.label && <Tag tone={LABEL_TONE[s.label] || "neutral"}>{s.label}</Tag>}
      </div>
      <p className="t-caption text-label-2">{s.model} · <Link to={`/run/${s.run_id}`} className="text-label-2 underline-offset-2 hover:text-label hover:underline">open replay</Link></p>
      <Row label="What it saw">
        {s.context ? (
          <p className="t-caption text-label-2">
            {s.context.files.length} RTL file{s.context.files.length === 1 ? "" : "s"} in the prompt{s.context.budget_tokens ? ` (budget ${s.context.budget_tokens.toLocaleString()} tokens)` : " (whole design)"}
            {s.context.left_out.length > 0 && <> · <strong className="text-err">left out: {s.context.left_out.join(", ")}</strong></>}
            {!s.context.recorded && " · recomputed from the case and budget (older run)"}
          </p>
        ) : <p className="t-caption text-label-2">Read files on demand with tools ({s.steps.length} tool calls).</p>}
        <p className="t-caption tnum text-label-2">{(s.tokens_in / 1000).toFixed(1)}k tokens in · {(s.tokens_out / 1000).toFixed(1)}k out</p>
      </Row>
      <Row label="Diagnosis">
        <p className="t-readable">{s.diagnosis?.root_cause || "No diagnosis"}</p>
        {s.diagnosis?.file && <p className="mono t-caption text-label-2">{s.diagnosis.file}:{s.diagnosis.line} · {s.diagnosis.confidence}</p>}
      </Row>
      <Row label={`Diff · ${diffLines.length} changed lines`}>
        {diffLines.length ? (
          <pre tabIndex={0} className="mono max-h-56 overflow-auto rounded-[8px] border border-sep bg-bg-3 py-2 text-[11px] leading-[18px]">
            {diffLines.slice(0, 30).map((l, i) => <span key={i} className={`block px-2.5 ${l.startsWith("+") ? "bg-ok-tint text-ok" : "bg-err-tint text-err"}`}>{l}</span>)}
          </pre>
        ) : <p className="t-caption text-label-2">No patch.</p>}
      </Row>
      <Row label="Verification">
        <p className="t-caption">Visible checks: {s.visible_fix === "1" ? "pass" : s.visible_fix === "0" ? "fail" : "–"} · Hidden tests: {s.hidden_pass === "1" ? "pass" : s.hidden_pass === "0" ? "fail" : "not run"}</p>
        <p className="t-caption text-label-2">{s.outcome?.replace(/_/g, " ")}{s.reason ? `: ${s.reason}` : ""}</p>
      </Row>
      <Row label="Cost">
        <p className="t-caption tnum">${(s.cost_usd || 0).toFixed(4)} · {Math.round(s.wall_s || 0)} s · {s.tokens_in ? Math.round((s.cached / s.tokens_in) * 100) : 0}% cached</p>
      </Row>
      {s.steps.length > 0 ? (
        <Row label="Investigation">
          <ol className="flex flex-col gap-1">
            {s.steps.map((st, i) => (
              <li key={i} className="t-caption flex gap-2"><span className="tnum w-5 shrink-0 text-right text-label-3">{i + 1}</span>
                <Link to={`/run/${s.run_id}`} className="truncate text-label hover:text-accent">{st.summary || st.tool}</Link></li>
            ))}
          </ol>
        </Row>
      ) : <div />}
    </article>
  );
}
