// The run's real event timeline, in order, including retries and rejected attempts (never a
// fake linear checklist). Tool calls are one line, expandable to arguments, output and a
// copyable command that reproduces them.
import { useState } from "react";
import { Check, ChevronRight, Copy, RotateCcw, X, Circle, Hand, Flag, Pause } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import type { AgentEvent } from "../lib/api";
import { Inline } from "./ui";

export type Step = {
  key: string;
  kind: "node" | "tool" | "rejected" | "review" | "verify" | "done" | "steer" | "paused";
  title: string;
  meta: string;
  status: "ok" | "fail" | "warn" | "current" | "info";
  tool?: { name: string; args: Record<string, unknown>; summary?: string; excerpt?: string; ok?: boolean };
  log?: string;          // the check log this step wrote, for "Open log"
};

/** The log a check step writes (latest run of that check). */
export function logFor(tool: string, args: Record<string, unknown>): string | undefined {
  if (tool === "run_lint") return "lint.log";
  if (tool === "run_synth") return "synth.log";
  if (tool === "run_sim") return args.test ? `sim_${String(args.test)}.log` : "sim.log";
  return undefined;
}

export function buildSteps(events: AgentEvent[], live: boolean): Step[] {
  const steps: Step[] = [];
  let pendingTool: Step | null = null;
  events.forEach((e, i) => {
    const k = `${i}`;
    switch (e.type) {
      case "checks": {
        const r = e.results as { ok: boolean; failed_tests?: string[]; sim?: { ok: boolean }; lint?: { ok: boolean }; synth?: { ok: boolean } };
        const failing = (["lint", "sim", "synth"] as const).filter((c) => r[c] && !r[c]!.ok);
        steps.push({ key: k, kind: "node", title: "Run checks", status: r.ok ? "ok" : "info", log: failing.length ? `${failing[0]}.log` : undefined,
                     meta: r.ok ? "all checks pass" : `${failing.join(", ")} failed${r.failed_tests?.length ? ` · ${r.failed_tests.slice(0, 3).join(", ")}` : ""}` });
        break;
      }
      case "plan":
        steps.push({ key: k, kind: "node", title: "Plan", status: "ok", meta: String(e.text || "").split("\n")[0].replace(/^[-*]\s*/, "").slice(0, 140) });
        break;
      case "tool_call":
        pendingTool = { key: k, kind: "tool", title: toolTitle(e), meta: "", status: "current",
                        log: logFor(String(e.tool), (e.args || {}) as Record<string, unknown>),
                        tool: { name: String(e.tool), args: (e.args || {}) as Record<string, unknown> } };
        steps.push(pendingTool);
        break;
      case "tool_result":
        if (pendingTool) {
          pendingTool.status = e.ok ? "ok" : "fail";
          pendingTool.meta = String(e.summary || "").replace(/^\w+: /, "");
          pendingTool.tool!.summary = String(e.summary || "");
          pendingTool.tool!.excerpt = e.excerpt ? String(e.excerpt) : undefined;
          pendingTool.tool!.ok = Boolean(e.ok);
          pendingTool = null;
        }
        break;
      case "diagnosis": {
        const d = (e.diagnosis || {}) as { root_cause?: string; confidence?: string; action?: string; file?: string; line?: number };
        steps.push({ key: k, kind: "node", title: d.action === "escalate" ? "Diagnose: escalate" : "Diagnose", status: "ok",
                     meta: `${(d.root_cause || "").split(". ")[0].slice(0, 110)}${d.confidence ? ` · ${cap(d.confidence)}` : ""}` });
        break;
      }
      case "diff": {
        const text = String(e.diff || e.text || "");
        const n = (text.match(/^[+-](?![+-])/gm) || []).length;
        steps.push({ key: k, kind: "node", title: "Propose fix", status: "ok", meta: `${n} changed line${n === 1 ? "" : "s"}` });
        break;
      }
      case "review":
        steps.push({ key: k, kind: "review", title: "Review", status: e.decision === "rejected" ? "warn" : "ok", meta: String(e.decision) });
        break;
      case "verify": {
        const seeds = (e.seeds as { ok: boolean }[] | undefined) || [];
        if (e.skipped) {
          steps.push({ key: k, kind: "verify", title: "Verify skipped", status: "warn", meta: "verify step off" });
        } else if (e.ok) {
          steps.push({ key: k, kind: "verify", title: "Verify", status: "ok",
                       meta: seeds.length > 1 ? `checks pass on ${seeds.filter((s) => s.ok).length} of ${seeds.length} seeds` : "all checks pass" });
        } else {
          const r = e.results as { failed_tests?: string[] } | undefined;
          steps.push({ key: k, kind: "rejected", title: "Fix rejected by the checks", status: "warn",
                       meta: `still failing${r?.failed_tests?.length ? `: ${r.failed_tests.slice(0, 3).join(", ")}` : ""} · back to investigating` });
        }
        break;
      }
      case "steer":
        steps.push({ key: k, kind: "steer", title: "Your note", status: "info", meta: String(e.text) });
        break;
      case "paused":
        steps.push({ key: k, kind: "paused", title: "Paused before applying", status: "current", meta: "resume to continue" });
        break;
      case "done":
        steps.push({ key: k, kind: "done", title: doneTitle(String(e.outcome)), status: e.outcome === "fixed" ? "ok" : e.outcome === "escalated" ? "warn" : "fail",
                     meta: String(e.reason || "").slice(0, 140) });
        break;
      case "node_start":
        if (e.node === "human_review" && live) steps.push({ key: k, kind: "review", title: "Waiting for your review", status: "current", meta: "" });
        break;
    }
  });
  return steps;
}

function cap(s: string) { return s.charAt(0).toUpperCase() + s.slice(1); }
function doneTitle(o: string) {
  return { fixed: "Fixed", escalated: "Escalated", not_fixed: "Not fixed", rejected: "Rejected", stopped: "Stopped",
           invalid_patch: "Patch did not apply", budget_exceeded: "Budget reached", error: "Error" }[o] || o;
}

function toolTitle(e: AgentEvent): string {
  const a = (e.args || {}) as Record<string, unknown>;
  switch (e.tool) {
    case "read_file": return `Read ${String(a.path).split("/").pop()}`;
    case "grep_design": return "Search the design";
    case "run_sim": return a.test ? `Run ${a.test}` : "Run simulation";
    case "run_lint": return "Run lint";
    case "run_synth": return "Run synthesis";
    case "probe_signals": return `Probe ${((a.signals as string[]) || []).length} signals`;
    case "list_signals": return a.module ? `List signals in ${a.module}` : "List modules";
    case "query_design_graph": return `Graph: ${a.kind} of ${a.signal}`;
    case "lookup_docs": return "Look up docs";
    case "search_past_fixes": return "Search past fixes";
    case "list_files": return "List files";
    default: return String(e.tool);
  }
}

export function reproduceCommand(casePath: string, tool: { name: string; args: Record<string, unknown> }): string {
  const json = JSON.stringify(tool.args).replace(/'/g, "'\\''");
  return `flowmedic tool ${tool.name} ${casePath} '${json}'`;
}

const CHECK_TOOLS = new Set(["run_sim", "run_lint", "run_synth"]);

function Glyph({ s }: { s: Step }) {
  const cls = "mt-0.5 shrink-0";
  if (s.kind === "rejected") return <RotateCcw size={16} className={`${cls} text-warn`} aria-label="rejected" />;
  if (s.kind === "steer") return <Hand size={16} className={`${cls} text-label-2`} aria-label="note" />;
  if (s.kind === "paused") return <Pause size={16} className={`${cls} text-accent`} aria-label="paused" />;
  if (s.kind === "done" && s.status === "warn") return <Flag size={16} className={`${cls} text-warn`} aria-label="escalated" />;
  if (s.status === "ok" && s.kind === "tool" && !CHECK_TOOLS.has(s.tool?.name || ""))
    return <Check size={16} className={`${cls} text-label-3`} aria-label="done" />;
  if (s.status === "ok") return <Check size={16} className={`${cls} text-ok`} aria-label="done" />;
  if (s.status === "fail") return <X size={16} className={`${cls} text-err`} aria-label="failed" />;
  if (s.status === "current") return <Circle size={16} className={`${cls} fill-accent text-accent`} aria-label="in progress" />;
  return <Circle size={16} className={`${cls} text-label-3`} aria-label="info" />;
}

export function Timeline({ steps, casePath, onOpen, onLog }: { steps: Step[]; casePath: string; onOpen: (s: Step) => void;
  onLog?: (log: string) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const reduce = useReducedMotion();
  return (
    <ol className="flex flex-col gap-0.5" aria-label="Events">
      {steps.map((s) => {
        const expanded = open === s.key;
        return (
          <motion.li key={s.key} initial={reduce ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.18 }}
                     className={`rounded-[8px] ${s.status === "current" ? "bg-accent-tint" : ""}`}>
            <button type="button" aria-expanded={s.tool ? expanded : undefined} disabled={!s.tool}
                    onClick={() => { if (s.tool) { setOpen(expanded ? null : s.key); onOpen(s); } }}
                    className="flex w-full gap-2.5 rounded-[8px] p-2 text-left enabled:hover:bg-bg-2 disabled:cursor-default">
              <Glyph s={s} />
              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="flex items-center gap-1 text-[13px] font-medium">
                  {s.title}
                  {s.tool && <ChevronRight size={14} aria-hidden="true" className={`text-label-3 transition-transform duration-150 ${expanded ? "rotate-90" : ""}`} />}
                </span>
                {s.meta && <span className="t-caption line-clamp-3 break-words text-label-2"><Inline text={s.meta} /></span>}
              </span>
            </button>
            {s.log && onLog && s.status !== "current" && (
              <button type="button" onClick={() => onLog(s.log!)} data-testid="open-log"
                      className="t-caption mb-1 ml-8 text-label-2 underline-offset-2 hover:text-label hover:underline">
                Open {s.log} at the first error
              </button>
            )}
            {expanded && s.tool && (
              <div className="mb-2 ml-8 mr-2 flex flex-col gap-2 border-l border-sep pl-3">
                <pre className="mono t-caption overflow-x-auto whitespace-pre-wrap text-label-2">{JSON.stringify(s.tool.args, null, 2)}</pre>
                {s.tool.excerpt && <pre tabIndex={0} className="mono t-caption max-h-48 overflow-auto whitespace-pre-wrap rounded-[6px] bg-bg-2 p-2">{s.tool.excerpt}</pre>}
                {!s.tool.excerpt && <p className="t-caption text-label-3">Output not recorded for this run (older runs keep summaries only).</p>}
                <div className="flex items-center gap-2">
                  <code className="mono t-caption min-w-0 flex-1 truncate text-label-2">{reproduceCommand(casePath, s.tool)}</code>
                  <button type="button" className="inline-flex h-7 items-center gap-1 rounded-[6px] px-2 text-accent hover:bg-bg-2"
                          onClick={() => navigator.clipboard?.writeText(reproduceCommand(casePath, s.tool!))}>
                    <Copy size={14} aria-hidden="true" /> Copy
                  </button>
                </div>
              </div>
            )}
          </motion.li>
        );
      })}
    </ol>
  );
}
