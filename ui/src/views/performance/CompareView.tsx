// Agent vs. one-shot drill-down (/performance/compare/:caseId): the same case, the agent's run beside
// the one-shot runs (whole design, and with a 24k-token context), with what each one saw and cost.
import { useEffect, useState } from "react";
import { Lock } from "lucide-react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Inline, NotLoaded, Segmented, Skeleton } from "../../ui/kit";

type Side = { run_id: string; condition: string; model: string; diagnosis?: { root_cause?: string } | null; label: string | null;
  outcome?: string; reason?: string; tokens_in?: number; tokens_out?: number; cost_usd?: number; wall_s?: number;
  context?: { files?: string[]; left_out?: string[]; budget_tokens?: number | null; recorded?: boolean } | null; steps: { tool: string; summary: string }[] };
type Cmp = { case_id: string; model: string; models: string[]; sides: Record<string, Side>; case: { design?: string; tier?: string } };

const COLS: [string, string][] = [["full", "Agent"], ["oneshot", "One-shot, whole design"], ["oneshot_ctx", "One-shot, 24k context"]];

export function CompareView({ caseId }: { caseId: string }) {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const [data, setData] = useState<Cmp | null>(null);
  const [error, setError] = useState("");
  const model = params.get("model") || "";
  useEffect(() => {
    let live = true;
    setData(null);
    fetch(`/api/compare/${encodeURIComponent(caseId)}${model ? `?model=${encodeURIComponent(model)}` : ""}`).then((r) => r.json())
      .then((d) => { if (live) setData(d); }).catch((e: unknown) => { if (live) setError(String(e)); });
    return () => { live = false; };
  }, [caseId, model]);
  if (error) return <p className="p-10 text-bad">{error}</p>;
  if (!data) return <div className="p-10"><Skeleton className="h-80" /></div>;
  return (
    <div className="px-11 pb-16 pt-8">
      <div className="text-[12px] text-t3">{data.case.design} · {data.case.tier} · <span className="mono">{caseId}</span></div>
      <h2 className="mt-2 text-[26px] font-bold tracking-[-0.5px]">Agent vs. one-shot</h2>
      {data.models.length > 1 && (
        <div className="mt-4">
          <Segmented label="Model" value={data.model} onChange={(m) => { const p = new URLSearchParams(params); p.set("model", m); setParams(p, { replace: true }); }}
                     options={data.models.map((m) => ({ value: m, label: m.split("/").pop() || m }))} />
        </div>
      )}
      <div className="mt-6 grid grid-cols-3 gap-4">
        {COLS.map(([key, title]) => {
          const s = data.sides[key];
          return (
            <section key={key} aria-label={title} className="flex flex-col rounded-[10px] border border-sep px-5 py-4">
              <h3 className="t-section">{title}</h3>
              {!s ? <div className="mt-3"><NotLoaded>No {title.toLowerCase()} run for this model.</NotLoaded></div> : (
                <>
                  <div className={`mt-2 text-[15px] font-semibold ${s.label === "fixed" ? "text-ok" : s.label ? "text-bad" : "text-t2"}`}>{s.label || s.outcome || "Not scored"}</div>
                  <dl className="mt-3 grid grid-cols-[90px_1fr] gap-y-1 text-[13px]">
                    <dt className="text-t3">Cost</dt><dd className="num">{s.cost_usd !== undefined && s.cost_usd !== null ? `$${s.cost_usd.toFixed(3)}` : "—"}</dd>
                    <dt className="text-t3">Time</dt><dd className="num">{s.wall_s ? `${Math.round(s.wall_s)} s` : "—"}</dd>
                    <dt className="text-t3">Tokens in</dt><dd className="num">{s.tokens_in?.toLocaleString() ?? "—"}</dd>
                    <dt className="text-t3">Tool calls</dt><dd className="num">{s.steps.length}</dd>
                  </dl>
                  {s.context && (
                    <div className="mt-3 text-[13px]">
                      <div className="t-label mb-1">What it saw</div>
                      <div className="text-t2">
                        {(s.context.files || []).length} file{(s.context.files || []).length === 1 ? "" : "s"} in the prompt
                        {s.context.left_out?.length ? <>; left out: <span className="mono">{s.context.left_out.join(", ")}</span></> : ""}
                      </div>
                    </div>
                  )}
                  {s.diagnosis?.root_cause && (
                    <div className="mt-3 text-[13.5px] leading-[1.5]">
                      <div className="t-label mb-1">Its diagnosis</div><Inline text={s.diagnosis.root_cause.split(/(?<=\.)\s/)[0]} />
                    </div>
                  )}
                  <span className="flex-1" />
                  <button type="button" onClick={() => navigate(`/run/${s.run_id}`)} className="mt-4 inline-flex items-center gap-1 self-start text-[13px] text-acc hover:underline">
                    <Lock size={12} aria-hidden="true" />Open Replay
                  </button>
                </>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}
