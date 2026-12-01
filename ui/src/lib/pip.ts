// Pip's activity state, driven by the agent's event stream. Pure functions, unit tested.
// The face never changes with confidence: nothing here reads a confidence value.

import type { AgentEvent } from "./api";

export const PIP_NAME = "Pip"; // rename the avatar here

export type PipMode =
  | "idle" | "reading" | "running" | "probing" | "thinking" | "needs_you" | "escalated" | "pass" | "fail";

export type PipState = {
  mode: PipMode;
  headline: string; // node-level status (announced to screen readers)
  detail: string; // tool-level detail (not announced)
  since: number; // ms timestamp the current mode started
  pending: { mode: PipMode; headline: string; detail: string } | null;
};

export const DWELL_MS = 400;

export const initialPip: PipState = { mode: "idle", headline: "Ready", detail: "", since: 0, pending: null };

const READING = new Set(["read_file", "grep_design", "lookup_docs", "search_past_fixes", "query_design_graph",
  "list_files", "list_signals"]);
const RUNNING = new Set(["run_lint", "run_sim", "run_synth"]);

const NODE_TEXT: Record<string, [PipMode, string]> = {
  setup_run: ["running", "Preparing a working copy of the case"],
  run_checks: ["running", "Running lint, simulation and synthesis to see what fails"],
  plan: ["thinking", "Planning the investigation"],
  investigate: ["reading", "Investigating the failure"],
  diagnose: ["thinking", "Forming a diagnosis"],
  propose_fix: ["thinking", "Writing a minimal fix"],
  human_review: ["needs_you", "Ready for your review"],
  verify: ["running", "Verifying the fix"],
  record: ["idle", "Recording the result"],
};

function argText(ev: AgentEvent): string {
  const a = (ev.args || {}) as Record<string, unknown>;
  switch (ev.tool) {
    case "read_file":
      return `Reading ${a.path}${a.start_line ? ` lines ${a.start_line}–${a.end_line}` : ""}`;
    case "grep_design":
      return `Searching the design for ${String(a.pattern).slice(0, 40)}`;
    case "run_sim":
      return a.test ? `Running ${a.test} to reproduce the failure` : "Running the simulation";
    case "run_lint":
      return "Running lint to check the RTL";
    case "run_synth":
      return "Running synthesis to check for latches and drivers";
    case "probe_signals": {
      const sig = (a.signals as string[] | undefined) || [];
      return `Probing ${sig.slice(0, 2).join(", ")}${sig.length > 2 ? ` and ${sig.length - 2} more` : ""} around cycles ${a.start_cycle}–${a.end_cycle} to find where values diverge`;
    }
    case "query_design_graph":
      return `Tracing ${a.kind} of ${a.signal} through the design graph`;
    case "list_signals":
      return `Listing signals${a.module ? ` in ${a.module}` : ""}`;
    case "lookup_docs":
      return "Looking up tool documentation";
    case "search_past_fixes":
      return "Searching past fixes for a similar failure";
    default:
      return `Calling ${String(ev.tool)}`;
  }
}

/** What an event would set Pip to (or null if the event does not change Pip). */
export function target(ev: AgentEvent): { mode: PipMode; headline?: string; detail: string } | null {
  switch (ev.type) {
    case "node_start": {
      const entry = NODE_TEXT[String(ev.node)];
      return entry ? { mode: entry[0], headline: entry[1], detail: "" } : null;
    }
    case "tool_call": {
      const tool = String(ev.tool);
      const mode: PipMode = tool === "probe_signals" ? "probing" : RUNNING.has(tool) ? "running" : READING.has(tool) ? "reading" : "reading";
      return { mode, detail: argText(ev) };
    }
    case "verify": {
      const seeds = (ev.seeds as { ok: boolean }[] | undefined) || [];
      const k = seeds.filter((s) => s.ok).length;
      const seedText = seeds.length > 1 ? ` on ${k} of ${seeds.length} seeds` : "";
      return ev.ok ? { mode: "pass", headline: "Checks pass", detail: `Checks pass${seedText}` }
                   : { mode: "fail", headline: "Checks still fail", detail: "The fix did not pass verification" };
    }
    case "paused":
      return { mode: "needs_you", headline: "Paused before applying the fix", detail: "Resume when ready" };
    case "done": {
      const outcome = String(ev.outcome);
      if (outcome === "escalated") return { mode: "escalated", headline: "A person should look", detail: String(ev.reason || "") };
      if (outcome === "fixed") return { mode: "pass", headline: "Checks pass", detail: String(ev.reason || "") };
      if (outcome === "rejected" || outcome === "stopped") return { mode: "idle", headline: outcome === "stopped" ? "Stopped" : "Fix rejected", detail: "" };
      return { mode: "fail", headline: "Not fixed", detail: String(ev.reason || "") };
    }
    default:
      return null;
  }
}

export type PipAction = { type: "event"; ev: AgentEvent; now: number } | { type: "tick"; now: number } | { type: "reset" };

/** Apply an event or a clock tick. A new mode replaces the current one only after the current
 * one has shown for DWELL_MS; meanwhile the latest change waits in `pending` (bursts coalesce). */
export function pipReducer(state: PipState, action: PipAction): PipState {
  if (action.type === "reset") return initialPip;
  if (action.type === "tick") {
    if (state.pending && action.now - state.since >= DWELL_MS) {
      return { ...state.pending, since: action.now, pending: null };
    }
    return state;
  }
  const t = target(action.ev);
  if (!t) return state;
  const next = { mode: t.mode, headline: t.headline ?? state.pending?.headline ?? state.headline, detail: t.detail };
  if (next.mode === state.mode && !state.pending) return { ...state, headline: next.headline, detail: next.detail };
  if (action.now - state.since >= DWELL_MS) return { ...next, since: action.now, pending: null };
  return { ...state, pending: next };
}

/** Fold a whole recorded event list (replay at a step) into a final state, ignoring dwell. */
export function pipAt(events: AgentEvent[]): PipState {
  let s = initialPip;
  for (const ev of events) {
    const t = target(ev);
    if (t) s = { mode: t.mode, headline: t.headline ?? s.headline, detail: t.detail, since: 0, pending: null };
  }
  return s;
}
