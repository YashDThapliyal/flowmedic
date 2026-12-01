// Results: the evaluation report as a page. Every rate shows k/n and its 95% Wilson interval.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, interval, pct, tierName, type Rate, type ResultsData } from "../lib/api";
import { ErrorState, Skeleton } from "../components/ui";
import { Explorer } from "./Explorer";

const ARM_STYLE: Record<string, { color: string; shape: "circle" | "square" | "triangle" }> = {
  // big model = accent, cheap model = neutral ink; the shape carries the condition
  "big one-shot": { color: "var(--accent)", shape: "circle" },
  "big agent": { color: "var(--accent)", shape: "square" },
  "cheap one-shot": { color: "var(--label-2)", shape: "circle" },
  "cheap agent": { color: "var(--label-2)", shape: "square" },
  "big one-shot, 24k context": { color: "var(--accent)", shape: "triangle" },
  "cheap one-shot, 24k context": { color: "var(--label-2)", shape: "triangle" },
};

function RateCell({ r }: { r: Rate }) {
  return (
    <span className="tnum">
      <span className="font-semibold">{pct(r)}</span>{" "}
      <span className="t-caption text-label-2">[{interval(r)}] {r.k}/{r.n}</span>
    </span>
  );
}

export function Results() {
  const [data, setData] = useState<ResultsData | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api.results().then(setData).catch((e) => setError(String(e.message || e))); }, []);
  if (error) return <ErrorState title="Results could not load" body={error} />;
  if (!data) return <div className="flex flex-col gap-3 p-8"><Skeleton className="h-8 w-72" /><Skeleton className="h-64" /></div>;

  return (
    <div className="h-full overflow-auto" tabIndex={0} aria-label="Results">
      <div className="mx-auto flex max-w-[1200px] flex-col gap-12 px-8 py-8">
        <header className="flex flex-col gap-2">
          <h1 className="t-title">Results</h1>
          <p className="t-readable max-w-3xl text-label-2">
            Cheap model with the harness ({data.models.cheap} agent) against a big model asked once ({data.models.big} one-shot), test split.
            A fix counts only if the visible checks and a hidden regression suite pass. Brackets are 95% Wilson intervals; k/n is fixed cases
            over cases. Verdicts use an exact McNemar test on the same cases.
          </p>
          <p className="t-caption tnum text-label-2">
            {data.totals.runs} scored runs · ${data.totals.spend_usd.toFixed(2)} spent · prompt caching saved ${data.totals.cache_saved_usd.toFixed(2)}
          </p>
        </header>

        <section aria-labelledby="explorer-h" className="order-last flex flex-col gap-3">
          <h2 id="explorer-h" className="t-section scroll-mt-16">Benchmark explorer</h2>
          <p className="t-caption text-label-2">Every scored case and condition; a cell opens that run's replay. Outcome labels only.</p>
          <Explorer />
        </section>

        <section aria-labelledby="pareto-h" className="flex flex-col gap-4">
          <h2 id="pareto-h" className="t-section">Cost against fix rate, by tier</h2>
          <Legend />
          <div className="grid grid-cols-1 gap-6 md:grid-cols-2 xl:grid-cols-3">
            {data.tiers.map((t) => <Pareto key={t.tier} tier={t} />)}
          </div>
        </section>

        <section aria-labelledby="tiers-h" className="flex flex-col gap-6">
          <h2 id="tiers-h" className="t-section">By tier</h2>
          {data.tiers.map((t) => (
            <div key={t.tier} className="flex flex-col gap-2">
              <div className="flex flex-wrap items-baseline gap-3">
                <h3 className="t-headline">{tierName(t.tier)}</h3>
                {t.small_sample && <span className="t-caption text-warn">Small sample (n&lt;10)</span>}
                {t.verdict && (
                  <span className="t-caption text-label-2">
                    Cheap agent vs big one-shot on the same {t.verdict.n} cases: {t.verdict.only_cheap_agent} vs {t.verdict.only_big_oneshot} solved by only one,
                    exact McNemar p={t.verdict.p.toFixed(2)}{t.verdict.p >= 0.05 ? " (no significant difference)" : ""}
                  </span>
                )}
              </div>
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="t-caption border-b border-sep text-label-2">
                    <th className="py-2 pr-4 font-normal">Condition</th>
                    <th className="py-2 pr-4 font-normal">{t.tier === "escalation" ? "Correct action" : "Fix (visible + hidden)"}</th>
                    <th className="py-2 pr-4 font-normal">Root cause</th>
                    <th className="py-2 pr-4 font-normal">False fix</th>
                    <th className="py-2 pr-4 text-right font-normal">Cost / case</th>
                    <th className="py-2 text-right font-normal">Per 1,000 sessions</th>
                  </tr>
                </thead>
                <tbody>
                  {t.arms.map((a) => (
                    <tr key={a.label} className="border-b border-sep">
                      <td className="py-2 pr-4">{a.label}</td>
                      <td className="py-2 pr-4"><RateCell r={a.fix} /></td>
                      <td className="py-2 pr-4"><RateCell r={a.root_cause} /></td>
                      <td className="py-2 pr-4"><RateCell r={a.false_fix} /></td>
                      <td className="tnum py-2 pr-4 text-right">${a.cost_per_case.toFixed(4)}</td>
                      <td className="tnum py-2 text-right">${a.cost_per_1000 < 100 ? a.cost_per_1000.toFixed(2) : a.cost_per_1000.toFixed(0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </section>

        <section aria-labelledby="cal-h" className="flex flex-col gap-3">
          <h2 id="cal-h" className="t-section">Confidence calibration</h2>
          <p className="t-caption text-label-2">Root cause right, by the confidence the agent stated (test split, full agent).</p>
          <table className="w-full max-w-2xl border-collapse text-left">
            <thead><tr className="t-caption border-b border-sep text-label-2"><th className="py-2 pr-4 font-normal">Model</th><th className="py-2 pr-4 font-normal">Stated</th><th className="py-2 font-normal">Right</th></tr></thead>
            <tbody>
              {data.calibration.map((c) => (
                <tr key={`${c.model}${c.confidence}`} className="border-b border-sep">
                  <td className="py-2 pr-4">{c.model}</td><td className="py-2 pr-4 capitalize">{c.confidence}</td><td className="py-2"><RateCell r={c.root_cause} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        {data.cirfix.length > 0 && (
          <section aria-labelledby="cf-h" className="flex flex-col gap-3">
            <h2 id="cf-h" className="t-section">External validation: CirFix (n = {data.cirfix[0].correct.n})</h2>
            <p className="t-caption max-w-3xl text-label-2">
              Bugs transplanted by hardware experts (ASPLOS 2022). Plausible = the CirFix oracle passes; correct = plausible and a hidden differential test against the golden design passes.
            </p>
            <Link to="/results?tier=cirfix" className="t-caption w-fit text-label-2 underline-offset-2 hover:text-label hover:underline">
              Open the {data.cirfix[0].correct.n} CirFix cases in the explorer (each cell opens its replay)
            </Link>
            <table className="w-full border-collapse text-left">
              <thead><tr className="t-caption border-b border-sep text-label-2"><th className="py-2 pr-4 font-normal">Condition</th><th className="py-2 pr-4 font-normal">Correct</th><th className="py-2 pr-4 font-normal">Plausible</th><th className="py-2 pr-4 font-normal">False fix</th><th className="py-2 text-right font-normal">Cost / case</th></tr></thead>
              <tbody>
                {data.cirfix.map((c) => (
                  <tr key={c.label} className="border-b border-sep">
                    <td className="py-2 pr-4">{c.label}</td><td className="py-2 pr-4"><RateCell r={c.correct} /></td>
                    <td className="py-2 pr-4"><RateCell r={c.plausible} /></td><td className="py-2 pr-4"><RateCell r={c.false_fix} /></td>
                    <td className="tnum py-2 text-right">${c.cost_per_case.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
      </div>
    </div>
  );
}

function Marker({ shape, x, y, color }: { shape: string; x: number; y: number; color: string }) {
  if (shape === "square") return <rect x={x - 5} y={y - 5} width={10} height={10} fill={color} stroke="var(--bg)" strokeWidth={1.5} />;
  if (shape === "triangle") return <path d={`M${x} ${y - 6} L${x + 6} ${y + 5} L${x - 6} ${y + 5} Z`} fill={color} stroke="var(--bg)" strokeWidth={1.5} />;
  return <circle cx={x} cy={y} r={5} fill={color} stroke="var(--bg)" strokeWidth={1.5} />;
}

function Pareto({ tier }: { tier: ResultsData["tiers"][number] }) {
  const W = 340, H = 212, L = 40, B = 40, T = 10, R = 10;
  const lx = (c: number) => L + ((Math.log10(Math.max(c, 3e-4)) - Math.log10(3e-4)) / (Math.log10(0.3) - Math.log10(3e-4))) * (W - L - R);
  const ly = (p: number) => T + (1 - p) * (H - T - B);
  return (
    <figure className="flex flex-col gap-1">
      <figcaption className="t-headline"><span>{tierName(tier.tier)}</span> <span className="t-caption font-normal text-label-2">n={tier.arms[0]?.fix.n}{tier.small_sample ? " · small sample" : ""}</span></figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img"
           aria-label={`${tier.tier}: ${tier.arms.map((a) => `${a.label} ${pct(a.fix)} at $${a.cost_per_case.toFixed(4)}`).join("; ")}`}>
        {[0, 0.5, 1].map((p) => (
          <g key={p}>
            <line x1={L} x2={W - R} y1={ly(p)} y2={ly(p)} stroke="var(--sep)" />
            <text x={L - 6} y={ly(p) + 4} textAnchor="end" fontSize={10} fill="var(--label-2)">{p * 100}%</text>
          </g>
        ))}
        {[1e-3, 1e-2, 1e-1].map((c) => (
          <text key={c} x={lx(c)} y={H - 22} textAnchor="middle" fontSize={10} fill="var(--label-2)">${c}</text>
        ))}
        <text x={(L + W - R) / 2} y={H - 4} textAnchor="middle" fontSize={10} fill="var(--label-2)">cost per case (log scale)</text>
        {tier.arms.map((a) => {
          const s = ARM_STYLE[a.label] || { color: "var(--label-2)", shape: "circle" };
          const x = lx(a.cost_per_case);
          return (
            <g key={a.label} className="cursor-default">
              <title>{`${a.label}: ${pct(a.fix)} fixed [${interval(a.fix)}], ${a.fix.k}/${a.fix.n} · $${a.cost_per_case.toFixed(4)} per case`}</title>
              <line x1={x} x2={x} y1={ly(a.fix.lo)} y2={ly(a.fix.hi)} stroke={s.color} strokeWidth={1} />
              <Marker shape={s.shape} x={x} y={ly(a.fix.p ?? 0)} color={s.color} />
              <circle cx={x} cy={ly(a.fix.p ?? 0)} r={12} fill="transparent" />
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

function Legend() {
  return (
    <ul className="t-caption flex flex-wrap gap-x-5 gap-y-2 text-label-2" aria-label="Legend">
      {Object.entries(ARM_STYLE).map(([label, s]) => (
        <li key={label} className="flex items-center gap-1.5">
          <svg width="14" height="14" viewBox="-7 -7 14 14" aria-hidden="true"><Marker shape={s.shape} x={0} y={0} color={s.color} /></svg>
          {label}
        </li>
      ))}
      <li>Cost axis is logarithmic; bars are 95% Wilson intervals.</li>
    </ul>
  );
}
