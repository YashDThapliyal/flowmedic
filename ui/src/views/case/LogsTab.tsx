// Logs: the agent's own step-by-step timeline, then every visible tool log with line numbers.
// Scoring logs (hidden*) are never listed by the API.
import { useEffect, useRef, useState } from "react";
import { api, type AgentEvent, type RunView } from "../../lib/api";
import { Skeleton } from "../../ui/kit";

export const STEPS = "__steps";
const NODE_LABEL: Record<string, string> = {
  setup_run: "Set up the run", run_checks: "Reproduce: run the checks", plan: "Plan", investigate: "Investigate",
  diagnose: "Diagnose", propose_fix: "Repair: propose a fix", verify: "Verify the fix", human_review: "Wait for your review", record: "Record the run",
};

export function eventLine(e: AgentEvent): string | null {
  const a = (e.args || {}) as Record<string, unknown>;
  switch (e.type) {
    case "node_start": return `${NODE_LABEL[String(e.node)] || String(e.node)}${Number(e.attempt) > 0 ? ` (attempt ${Number(e.attempt) + 1})` : ""}`;
    case "tool_call": return `${String(e.tool)}(${Object.entries(a).map(([k, v]) => `${k}=${Array.isArray(v) ? v.join(",") : String(v)}`).join(", ").slice(0, 160)})`;
    case "tool_result": return `→ ${e.ok ? "" : "failed: "}${String(e.summary || "")}`;
    case "checks": return `Checks: ${["lint", "sim", "synth"].map((k) => `${k} ${(e.results as Record<string, { ok?: boolean }>)?.[k]?.ok ? "pass" : "fail"}`).join(" · ")}`;
    case "plan": return "Plan written";
    case "diagnosis": return `Diagnosis: ${String((e.diagnosis as { root_cause?: string })?.root_cause || "").slice(0, 160)}`;
    case "diff": return e.error ? `Patch did not apply: ${String(e.error)}` : "Fix proposed";
    case "verify": return `Verification ${e.ok ? "passed" : "failed"}${e.branch ? ` on ${String(e.branch)}` : ""}`;
    case "review": return `Review: ${String(e.decision)}`;
    case "info": return String(e.text || "");
    case "done": return `Finished: ${String(e.outcome)}`;
    default: return null;
  }
}

export function LogsTab({ view, log, line, onOpen }: { view: RunView; log: string; line: number | null; onOpen: (name: string, line?: number | null) => void }) {
  const current = log || STEPS;
  return (
    <div className="flex min-h-[420px] gap-4">
      <nav aria-label="Logs" className="flex w-[180px] shrink-0 flex-col gap-0.5">
        {[STEPS, ...view.logs].map((name) => (
          <button key={name} type="button" onClick={() => onOpen(name === STEPS ? "" : name)} aria-current={current === name}
                  className={`rounded-[6px] px-2.5 py-1.5 text-left text-[13px] ${current === name ? "bg-sel font-semibold" : "hover:bg-fill"}`}>
            {name === STEPS ? "Agent timeline" : <span className="mono text-[12.5px]">{name}</span>}
          </button>
        ))}
      </nav>
      <div className="min-w-0 flex-1">
        {current === STEPS ? <Timeline events={view.events} /> : <LogText runId={view.run_id} name={current} line={line} />}
      </div>
    </div>
  );
}

function Timeline({ events }: { events: AgentEvent[] }) {
  const rows = events.map((e) => ({ e, text: eventLine(e) })).filter((r) => r.text);
  return (
    <ol className="rounded-[8px] border border-sep bg-code py-2 text-[12.5px]" aria-label="Agent timeline">
      {rows.map(({ e, text }, i) => (
        <li key={i} className={`flex gap-3 px-3 py-[3px] ${e.type === "node_start" ? "mt-1.5 font-semibold text-t1" : "text-t2"}`}>
          <span className="w-12 shrink-0 text-right text-gutter num">{Number(e.t).toFixed(1)}s</span>
          <span className={`min-w-0 ${e.type === "tool_call" ? "mono text-[12px]" : ""}`}>{text}</span>
        </li>
      ))}
    </ol>
  );
}

function LogText({ runId, name, line }: { runId: string; name: string; line: number | null }) {
  const [text, setText] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let live = true;
    setText(null);
    api.log(runId, name).then((r) => { if (live) setText(r.text); }).catch((e: unknown) => { if (live) setText(`Could not load ${name}: ${e instanceof Error ? e.message : String(e)}`); });
    return () => { live = false; };
  }, [runId, name]);
  useEffect(() => { ref.current?.querySelector("[data-hit]")?.scrollIntoView({ block: "center" }); }, [text, line]);
  if (text === null) return <Skeleton className="h-64" />;
  return (
    <div ref={ref} className="mono max-h-[70vh] overflow-auto rounded-[8px] border border-sep bg-code py-2 text-[12px] leading-[1.7]">
      {text.split("\n").map((l, i) => (
        <div key={i} data-hit={i + 1 === line ? "" : undefined} className={`flex ${i + 1 === line ? "bg-bad-bg text-t1" : "text-t2"}`}>
          <span className="w-12 shrink-0 select-none pr-3 text-right text-gutter num">{i + 1}</span><span className="whitespace-pre pr-4">{l}</span>
        </div>
      ))}
    </div>
  );
}
