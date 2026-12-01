// /showcase (13C): a one-page launch-style page. Every number is computed from the Results API
// (test split) and footnoted; every image is a real screenshot taken from replay mode
// (`make showcase`). No stock imagery, gradients or glows. Reveals once on scroll; static under
// reduced motion.
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { api, tierName, type Rate, type ResultsData } from "../lib/api";
import { Pip } from "../components/Pip";
import { Skeleton } from "../components/ui";

const DEMO_RUN = "rv32_soc_bug_014-20261124-074806-c1a2";
const REPO_URL = (import.meta.env.VITE_REPO_URL as string | undefined) || "";
const EASE = [0.22, 1, 0.36, 1] as const;

type Sum = { k: number; n: number };
const add = (a: Sum, r?: Rate): Sum => (r ? { k: a.k + r.k, n: a.n + r.n } : a);
const pctOf = (s: Sum) => (s.n ? Math.round((100 * s.k) / s.n) : 0);

/** The few numbers the page states, all from the test split. */
function numbers(d: ResultsData) {
  const fixTiers = d.tiers.filter((t) => t.tier !== "escalation");
  const arm = (t: ResultsData["tiers"][number], label: string) => t.arms.find((a) => a.label === label);
  let cheapAgent: Sum = { k: 0, n: 0 }, bigOne: Sum = { k: 0, n: 0 };
  const ratios: number[] = [];
  for (const t of fixTiers) {
    cheapAgent = add(cheapAgent, arm(t, "cheap agent")?.fix);
    bigOne = add(bigOne, arm(t, "big one-shot")?.fix);
    const a = arm(t, "cheap agent"), b = arm(t, "big one-shot");
    if (a && b && a.cost_per_case > 0 && !t.small_sample) ratios.push(b.cost_per_case / a.cost_per_case);   // n >= 10 tiers only
  }
  const scale = d.tiers.find((t) => t.tier === "scale");
  const cirfix = d.cirfix.find((c) => c.label === "cheap agent");
  const esc = d.tiers.find((t) => t.tier === "escalation");
  return {
    cheapAgent, bigOne,
    scaleAgent: scale && arm(scale, "cheap agent")?.fix,
    scaleCtx: scale && arm(scale, "big one-shot, 24k context")?.fix,
    costLo: ratios.length ? Math.min(...ratios) : null, costHi: ratios.length ? Math.max(...ratios) : null,
    // "no significant difference": every tier's paired exact McNemar test has p >= 0.05
    noDifference: d.tiers.every((t) => !t.verdict || t.verdict.p >= 0.05),
    small: d.tiers.filter((t) => t.small_sample).map((t) => `${tierName(t.tier).toLowerCase()} (n=${t.arms[0]?.fix.n})`),
    ratioTiers: fixTiers.filter((t) => !t.small_sample).map((t) => tierName(t.tier).toLowerCase()),
    models: d.models,
    cirfix: cirfix?.correct, escAgent: esc && arm(esc, "cheap agent")?.fix,
    cheapCost: fixTiers.map((t) => arm(t, "cheap agent")?.cost_per_case || 0),
  };
}

function Reveal({ children, className = "" }: { children: ReactNode; className?: string }) {
  const reduce = useReducedMotion();
  if (reduce) return <div className={className}>{children}</div>;
  return (
    <motion.div className={className} initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.25 }} transition={{ duration: 0.6, ease: EASE }}>
      {children}
    </motion.div>
  );
}

function Shot({ name, alt }: { name: string; alt: string }) {
  return (
    <figure className="overflow-hidden rounded-[14px] border border-sep">
      <img src={`/showcase/${name}-light.png`} alt={alt} className="showcase-light block w-full" loading="lazy" />
      <img src={`/showcase/${name}-dark.png`} alt={alt} className="showcase-dark block w-full" loading="lazy" />
    </figure>
  );
}

function Fn({ n }: { n: number }) {
  return <sup className="t-caption ml-0.5 align-super font-normal text-label-2"><a href={`#fn-${n}`} aria-label={`footnote ${n}`}>{n}</a></sup>;
}

export function Showcase() {
  const [data, setData] = useState<ResultsData | null>(null);
  useEffect(() => { api.results().then(setData).catch(() => setData(null)); }, []);
  const n = data ? numbers(data) : null;

  return (
    <div className="h-full overflow-auto" tabIndex={0} aria-label="FlowMedic showcase">
      <div className="mx-auto flex max-w-[1040px] flex-col px-8">
        {/* hero */}
        <section className="flex flex-col items-center gap-6 py-32 text-center" aria-labelledby="hero-h">
          <span className="blink-once"><Pip mode="idle" size={96} animate /></span>
          <p className="text-[21px] font-semibold text-label-2">FlowMedic.</p>
          <h1 id="hero-h" className="text-[88px] font-semibold leading-[1.05] tracking-[-0.02em]">Failed chip runs, diagnosed.</h1>
          <p className="max-w-[640px] text-[20px] leading-[1.5] text-label-2">
            An agent that investigates lint, simulation and synthesis failures the way an engineer would, shows its evidence, and waits for your approval.
          </p>
          {n?.scaleAgent && (
            <p className="text-[17px] text-label-2">
              A small model with the harness fixed <span className="tnum font-semibold text-label">{n.scaleAgent.k} of {n.scaleAgent.n}</span> bugs
              in a 3.2k-line RISC-V SoC.<Fn n={1} />
            </p>
          )}
          <Link to={`/run/${DEMO_RUN}?play=1`} className="mt-2 inline-flex h-11 items-center rounded-full bg-accent px-6 text-[17px] font-semibold text-white hover:brightness-110">
            Watch a replay
          </Link>
        </section>

        {/* highlights */}
        <Reveal>
          <ul className="grid grid-cols-2 gap-4 lg:grid-cols-4" aria-label="Highlights">
            {n ? [
              [`${pctOf(n.cheapAgent)}%`, <>of {n.cheapAgent.n} test bugs fixed by the cheap agent<Fn n={2} /></>],
              [n.costLo !== null && n.costHi !== null ? `${Math.round(n.costLo)}–${Math.round(n.costHi)}x` : "–", <>lower cost per case than the frontier model asked once<Fn n={3} /></>],
              [n.scaleCtx ? `${Math.round(100 * (n.scaleCtx.p ?? 0))}%` : "–", <>for one prompt under a 24k-token context on the SoC<Fn n={4} /></>],
              [n.cirfix ? `${n.cirfix.k}/${n.cirfix.n}` : "–", <>expert-planted CirFix bugs fixed and confirmed by hidden tests<Fn n={5} /></>],
            ].map(([big, small], i) => (
              <li key={i} className="flex flex-col gap-2 rounded-[14px] bg-bg-2 p-6">
                <span className="tnum text-[48px] font-semibold leading-none">{big}</span>
                <span className="text-[15px] leading-[1.4] text-label-2">{small}</span>
              </li>
            )) : Array.from({ length: 4 }, (_, i) => <li key={i}><Skeleton className="h-36" /></li>)}
          </ul>
        </Reveal>

        {/* feature sections */}
        <Feature eyebrow="Investigation" title="Follows the signal."
                 body="It reads, searches and probes like an engineer. The graph shows its path through the driver chain, ending at the line it fixed."
                 shot="graph" alt="Graph tab: the agent's numbered path through the design, ending at the root-cause signal" />
        <Feature eyebrow="Judgment" title="Knows when to ask."
                 body={<>When the evidence points at the testbench or the spec, it escalates instead of patching. Here it found a flaky watchdog and stopped.<Fn n={6} /></>}
                 shot="escalation" alt="An escalated case: the agent cites the testbench watchdog line and asks for human review" />
        <Feature eyebrow="Verification" title="Checks its own work."
                 body={<>Every fix is re-run on the checks before you see it. Scoring adds hidden regression tests, and a never-empty list says what was not verified.<Fn n={7} /></>}
                 shot="gate" alt="Case view with the waveform at the failing cycle and the review gate" />
        <Feature eyebrow="Results" title="Small model, real results."
                 body={n ? <>The cheap agent fixed {n.cheapAgent.k} of {n.cheapAgent.n}; the frontier model asked once fixed {n.bigOne.k} of {n.bigOne.n}.{n.noDifference ? " No significant difference on any tier." : " The difference is significant on at least one tier."}<Fn n={2} /></> : "Loading the benchmark…"}
                 shot="results" alt="Fix rate against cost per case for each tier, with 95% intervals" />

        {/* how it works */}
        <section className="py-32" aria-labelledby="how-h">
          <Reveal>
            <h2 id="how-h" className="text-[52px] font-semibold leading-[1.1] tracking-[-0.01em]">How it works.</h2>
            <ol className="mt-12 grid grid-cols-1 gap-8 md:grid-cols-4">
              {[["Detect", "The nightly lint, simulation or synthesis run fails. The queue groups failures by signature."],
                ["Investigate", "The agent reproduces it, reads the design, probes signals and queries the design graph."],
                ["Propose", "It writes a diagnosis and a minimal patch, then re-runs the checks on a branch."],
                ["Approve", "You review the evidence and the gate. Nothing merges without you."]].map(([t, b], i) => (
                <li key={t} className="flex flex-col gap-2 border-t border-sep pt-4">
                  <span className="t-caption tnum text-label-2">{i + 1}</span>
                  <span className="text-[21px] font-semibold">{t}</span>
                  <span className="text-[17px] leading-[1.45] text-label-2">{b}</span>
                </li>
              ))}
            </ol>
          </Reveal>
        </section>

        {/* results in large numerals */}
        {n && (
          <section className="border-t border-sep py-32" aria-labelledby="res-h">
            <Reveal>
              <h2 id="res-h" className="text-[52px] font-semibold leading-[1.1] tracking-[-0.01em]">The numbers.</h2>
              <dl className="mt-12 grid grid-cols-1 gap-10 md:grid-cols-3">
                <Stat value={`${n.cheapAgent.k}/${n.cheapAgent.n}`} label={<>fixed by the cheap agent on the test split<Fn n={2} /></>} />
                <Stat value={`${n.bigOne.k}/${n.bigOne.n}`} label={<>fixed by the frontier model asked once<Fn n={2} /></>} />
                <Stat value={Math.max(...n.cheapCost) < 0.01 ? "<1¢" : `$${Math.max(...n.cheapCost).toFixed(3)}`} label={<>cheap agent cost per case, on every tier<Fn n={3} /></>} />
              </dl>
            </Reveal>
          </section>
        )}

        {/* closing */}
        <section className="flex flex-col items-center gap-6 border-t border-sep py-32 text-center">
          <h2 className="text-[52px] font-semibold leading-[1.1] tracking-[-0.01em]">Evidence first.</h2>
          <div className="flex flex-wrap justify-center gap-3">
            {REPO_URL
              ? <a href={REPO_URL} className="inline-flex h-11 items-center rounded-full bg-accent px-6 text-[17px] font-semibold text-white hover:brightness-110">View the code</a>
              : <span className="inline-flex h-11 items-center rounded-full border border-sep px-6 text-[17px] text-label-2" title="Set VITE_REPO_URL when the repository is published">View the code: this repository</span>}
            <Link to="/results" className="inline-flex h-11 items-center rounded-full border border-sep px-6 text-[17px] font-semibold text-label hover:bg-bg-2">See the benchmark</Link>
          </div>
        </section>

        {/* footnotes */}
        <footer className="border-t border-sep py-12" aria-label="Footnotes">
          <ol className="t-caption flex max-w-[760px] flex-col gap-2 text-label-2">
            <li id="fn-1">1. Scale tier (PicoRV32 SoC, about 3.2k lines of RTL), test split, {n?.models.cheap} with the harness: fixed = visible checks and hidden regression suite pass{n?.scaleAgent ? `; ${n.scaleAgent.k}/${n.scaleAgent.n}, 95% interval ${Math.round(100 * n.scaleAgent.lo)}–${Math.round(100 * n.scaleAgent.hi)}%` : ""}. See results/report.md.</li>
            <li id="fn-2">2. Test split, normal, hard, scale, end-to-end and flow tiers (escalation is scored separately). Cheap agent = {n?.models.cheap} with the harness; frontier one-shot = {n?.models.big} with the whole design in one call. Exact McNemar tests on the same cases{n?.small.length ? `; small samples: ${n.small.join(", ")}` : ""}.</li>
            <li id="fn-3">3. Mean API cost per case per tier, from token usage at list prices, prompt caching included. The cost ratio uses tiers with n ≥ 10{n ? ` (${n.ratioTiers.join(", ")})` : ""}; small-sample tiers are left out.</li>
            <li id="fn-4">4. {n?.models.big} one-shot when the prompt is capped at 24k tokens, so the largest RTL file is left out; scale tier{n?.scaleCtx ? `, ${n.scaleCtx.k}/${n.scaleCtx.n} fixed` : ""}.</li>
            <li id="fn-5">5. {n?.cirfix?.n} bugs from CirFix (ASPLOS 2022), converted to FlowMedic cases; correct = the CirFix oracle and a hidden differential test against the golden design both pass. See results/cirfix_notes.md.</li>
            <li id="fn-6">6. Escalation tier{n?.escAgent ? `: the cheap agent took the right action on ${n.escAgent.k} of ${n.escAgent.n} cases (small sample)` : ""}.</li>
            <li id="fn-7">7. The review gate in the case view; hidden tests run only in offline scoring, never during the agent's run.</li>
          </ol>
        </footer>
      </div>
    </div>
  );
}

function Feature({ eyebrow, title, body, shot, alt }: { eyebrow: string; title: string; body: ReactNode; shot: string; alt: string }) {
  return (
    <section className="flex flex-col gap-10 py-32" aria-label={title}>
      <Reveal className="flex max-w-[720px] flex-col gap-4">
        <span className="t-eyebrow">{eyebrow}</span>
        <h2 className="text-[52px] font-semibold leading-[1.1] tracking-[-0.01em]">{title}</h2>
        <p className="text-[20px] leading-[1.5] text-label-2">{body}</p>
      </Reveal>
      <Reveal><Shot name={shot} alt={alt} /></Reveal>
    </section>
  );
}

function Stat({ value, label }: { value: string; label: ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <dt className="sr-only">{typeof label === "string" ? label : "Result"}</dt>
      <dd className="tnum text-[64px] font-semibold leading-none">{value}</dd>
      <dd className="text-[17px] text-label-2">{label}</dd>
    </div>
  );
}
