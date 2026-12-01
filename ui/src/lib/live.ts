// Live run state derived from the event stream (pure functions, unit tested).
import type { AgentEvent } from "./api";

export const STAGES = ["Reproduce", "Investigate", "Diagnose", "Repair", "Verify", "Review"] as const;
export type Stage = (typeof STAGES)[number];
const NODE_STAGE: Record<string, Stage> = {
  setup_run: "Reproduce", run_checks: "Reproduce", plan: "Investigate", investigate: "Investigate", diagnose: "Diagnose",
  propose_fix: "Repair", verify: "Verify", human_review: "Review", record: "Review",
};

export function currentStage(events: AgentEvent[]): { stage: Stage; attempt: number } {
  const last = [...events].reverse().find((e) => e.type === "node_start");
  return { stage: (last && NODE_STAGE[String(last.node)]) || "Reproduce", attempt: Number(last?.attempt || 0) + 1 };
}

export type Part = { text: string; code?: boolean };
const code = (text: string): Part => ({ text: text.length > 48 ? `${text.slice(0, 47)}…` : text, code: true });

/** The "Now" line: what the agent is doing at this moment, as text with code spans. */
export function nowLine(events: AgentEvent[]): Part[] {
  const lastNode = [...events].reverse().find((e) => e.type === "node_start");
  const lastCall = [...events].reverse().find((e) => e.type === "tool_call");
  const callIsCurrent = lastCall && lastNode && lastCall.t >= lastNode.t;
  if (callIsCurrent) {
    const a = (lastCall.args || {}) as Record<string, unknown>;
    const list = (v: unknown) => (Array.isArray(v) ? v.map(String) : v ? [String(v)] : []);
    switch (lastCall.tool) {
      case "probe_signals": {
        const sigs = list(a.signals).slice(0, 2);
        const mid = a.start_cycle !== undefined && a.end_cycle !== undefined ? Math.round((Number(a.start_cycle) + Number(a.end_cycle)) / 2) : null;
        const parts: Part[] = [{ text: "Probing " }];
        sigs.forEach((s, i) => { if (i) parts.push({ text: " and " }); parts.push(code(s)); });
        if (mid !== null) parts.push({ text: ` around cycle ${mid}` });
        return parts;
      }
      case "read_file": return [{ text: "Reading " }, code(String(a.path || "a file")),
        ...(a.start_line ? [{ text: ` lines ${a.start_line}–${a.end_line ?? ""}` }] : [])];
      case "grep_design": return [{ text: "Searching the design for " }, code(String(a.pattern || ""))];
      case "run_sim": return a.test ? [{ text: "Running the " }, code(String(a.test)), { text: " test" }] : [{ text: "Running the simulation" }];
      case "run_lint": return [{ text: "Running lint" }];
      case "run_synth": return [{ text: "Running synthesis" }];
      case "list_signals": return [{ text: "Listing the signals of " }, code(String(a.module || "the design"))];
      case "list_files": return [{ text: "Listing the design's files" }];
      case "lookup_docs": return [{ text: "Looking up " }, code(String(a.query || "")), { text: " in the tool docs" }];
      case "search_past_fixes": return [{ text: "Searching past fixes for a similar failure" }];
      case "query_design_graph": return [{ text: "Tracing " }, code(String(a.signal || "")), { text: " in the design graph" }];
      default: return [{ text: `Running ${String(lastCall.tool)}` }];
    }
  }
  const node = String(lastNode?.node || "setup_run");
  return [{ text: ({
    setup_run: "Setting up a copy of the case", run_checks: "Reproducing the failure: lint, simulation, synthesis", plan: "Planning the investigation",
    investigate: "Choosing the next check", diagnose: "Writing the diagnosis", propose_fix: "Writing a repair", verify: "Verifying the repair",
    human_review: "Waiting for your review", record: "Recording the run",
  } as Record<string, string>)[node] || node }];
}

export type Found = { n: number; tool: string; text: string; t: number; pending: boolean };

/** Evidence so far: each finished tool call (newest last), then the one still running. */
export function evidenceSoFar(events: AgentEvent[]): Found[] {
  const out: Found[] = [];
  let pending: AgentEvent | null = null;
  for (const e of events) {
    if (e.type === "tool_call") pending = e;
    else if (e.type === "tool_result" && pending) {
      out.push({ n: out.length + 1, tool: String(e.tool), text: String(e.summary || ""), t: Number(e.t), pending: false });
      pending = null;
    }
  }
  if (pending) out.push({ n: out.length + 1, tool: String(pending.tool), text: "", t: Number(pending.t), pending: true });
  return out;
}

/** Verification attempts that bounced the run back to investigating. */
export function failedAttempts(events: AgentEvent[]): { attempt: number; summary: string }[] {
  const out: { attempt: number; summary: string }[] = [];
  let attempt = 1;
  for (const e of events) {
    if (e.type === "node_start" && e.node === "verify") attempt = Number(e.attempt || 0) + 1;
    if (e.type === "verify" && e.ok === false && !e.skipped) {
      const r = (e.results || {}) as { sim?: { summary?: string }; lint?: { ok?: boolean }; synth?: { ok?: boolean }; failed_tests?: string[] };
      const failing = r.failed_tests?.length ? `${r.failed_tests.join(", ")} still failed` : (r.sim?.summary || "the checks still failed").split("\n")[0];
      out.push({ attempt, summary: failing });
    }
  }
  return out;
}

export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** When a run started, from its id (case-YYYYMMDD-HHMMSS-xxxx, local time). */
export function runStart(runId: string): Date | null {
  const m = runId.match(/-(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})-[0-9a-f]{4}$/);
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]) : null;
}
