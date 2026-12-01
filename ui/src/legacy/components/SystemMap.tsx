// System map (13D): the architecture diagram as a live view of a run. Each event lights up the
// component it used (accent outline, brief fade); counts and time spent accumulate per component.
// Driven by the same event list as the case view, so replays animate in sync.
import { useMemo } from "react";
import { useReducedMotion } from "motion/react";
import type { AgentEvent } from "../lib/api";

export type Comp = "ui" | "agent" | "llm" | "retrieval" | "mcp" | "graph" | "docker" | "db";

const BOXES: Record<Comp, { x: number; y: number; w: number; title: string; sub: string; side: "ai" | "tool" | "people" }> = {
  ui: { x: 230, y: 24, w: 220, title: "Engineer: CLI or review UI", sub: "approves or rejects", side: "people" },
  retrieval: { x: 30, y: 110, w: 150, title: "Retrieval", sub: "docs and past fixes", side: "ai" },
  agent: { x: 200, y: 110, w: 280, title: "LangGraph agent", sub: "plans, investigates, fixes", side: "ai" },
  llm: { x: 500, y: 110, w: 150, title: "LLM", sub: "the reasoning", side: "ai" },
  mcp: { x: 200, y: 210, w: 280, title: "MCP server: eda-tools", sub: "lint, sim, synth, probe, graph", side: "tool" },
  graph: { x: 500, y: 210, w: 150, title: "Design graph", sub: "Neo4j or NetworkX", side: "tool" },
  db: { x: 30, y: 310, w: 150, title: "Run database", sub: "events, records, memory", side: "people" },
  docker: { x: 200, y: 310, w: 280, title: "Docker toolchain", sub: "Verilator, Icarus, Yosys", side: "tool" },
};
const H = 56;
const EDGES: [Comp, Comp][] = [["ui", "agent"], ["agent", "retrieval"], ["agent", "llm"], ["agent", "mcp"], ["mcp", "graph"], ["mcp", "docker"], ["retrieval", "db"], ["agent", "db"]];
const DOCKER_TOOLS = new Set(["run_sim", "run_lint", "run_synth", "probe_signals", "list_signals"]);
const LLM_EVENTS = new Set(["plan", "diagnosis", "diff"]);

/** Which components an event used. */
export function componentsOf(e: AgentEvent): Comp[] {
  switch (e.type) {
    case "tool_call": {
      const t = String(e.tool);
      if (t === "lookup_docs" || t === "search_past_fixes") return ["agent", "retrieval"];
      if (t === "query_design_graph") return ["agent", "mcp", "graph"];
      return DOCKER_TOOLS.has(t) ? ["agent", "mcp", "docker"] : ["agent", "mcp"];
    }
    case "checks": case "verify": return ["agent", "docker"];
    case "node_start": return e.node === "human_review" ? ["agent", "ui"] : ["agent"];
    case "review": case "steer": return ["ui", "agent"];
    case "run_start": case "done": return ["agent", "db"];
    default: return LLM_EVENTS.has(e.type) ? ["agent", "llm"] : [];
  }
}

/** Call counts and seconds spent per component over the events shown. */
export function tally(events: AgentEvent[]): Record<Comp, { calls: number; secs: number }> {
  const out = Object.fromEntries(Object.keys(BOXES).map((k) => [k, { calls: 0, secs: 0 }])) as Record<Comp, { calls: number; secs: number }>;
  let prevT = 0;
  let open: { comps: Comp[]; t: number } | null = null;
  for (const e of events) {
    const t = Number(e.t || prevT);
    const comps = componentsOf(e).filter((c) => c !== "agent");
    if (e.type === "tool_result" && open) {
      for (const c of open.comps) out[c].secs += Math.max(0, t - open.t);
      open = null;
    } else if (e.type === "tool_call") {
      for (const c of comps) out[c].calls += 1;
      open = { comps, t };
    } else if (LLM_EVENTS.has(e.type)) {          // the model's time: since the previous event
      out.llm.calls += 1;
      out.llm.secs += Math.max(0, t - prevT);
    } else {
      for (const c of comps) out[c].calls += 1;
    }
    if (e.type === "node_start") out.agent.calls += 1;
    prevT = t;
  }
  return out;
}

const fill = { ai: "var(--bg)", tool: "var(--bg)", people: "var(--bg-2)" };   // neutral: the accent marks activity

export function SystemMap({ events, compact = false }: { events: AgentEvent[]; compact?: boolean }) {
  const reduce = useReducedMotion();
  const counts = useMemo(() => tally(events), [events]);
  // the latest step that used something (a tool result keeps its tool lit until the next step)
  const last = [...events].reverse().find((e) => componentsOf(e).length > 0);
  const active = new Set(last ? componentsOf(last) : []);
  const center = (c: Comp) => ({ x: BOXES[c].x + BOXES[c].w / 2, y: BOXES[c].y + H / 2 });
  return (
    <svg viewBox="0 0 680 390" className="w-full" role="img" data-testid="system-map"
         aria-label={`System map. ${last ? `Now: ${[...active].join(", ")}.` : ""} ${Object.entries(counts).filter(([, v]) => v.calls).map(([k, v]) => `${BOXES[k as Comp].title}: ${v.calls} calls`).join("; ")}`}>
      {EDGES.map(([a, b]) => {
        const p = center(a), q = center(b);
        const hot = active.has(a) && active.has(b);
        // agent -> run database goes down the gap left of the MCP box instead of across it
        const d = a === "agent" && b === "db" ? `M200 150 H190 V338 H180` : `M${p.x} ${p.y} L${q.x} ${q.y}`;
        return <path key={`${a}${b}`} d={d} fill="none" stroke={hot ? "var(--accent)" : "var(--sep)"} strokeWidth={hot ? 2 : 1}
                     style={{ transition: reduce ? undefined : "stroke 400ms ease-out" }} />;
      })}
      {(Object.keys(BOXES) as Comp[]).map((c) => {
        const b = BOXES[c], on = active.has(c), n = counts[c];
        return (
          <g key={c} data-component={c} data-active={on || undefined}>
            <rect x={b.x} y={b.y} width={b.w} height={H} rx={8} fill={fill[b.side]}
                  stroke={on ? "var(--accent)" : "var(--sep)"} strokeWidth={on ? 2 : 1}
                  style={{ transition: reduce ? undefined : "stroke 400ms ease-out, stroke-width 400ms ease-out" }} />
            <text x={b.x + b.w / 2} y={b.y + (compact ? 33 : 22)} textAnchor="middle" fontSize={compact ? 15 : 13} fontWeight={600} fill="var(--label)">{b.title}</text>
            {!compact && <text x={b.x + b.w / 2} y={b.y + 40} textAnchor="middle" fontSize={11} fill="var(--label-2)">
              {n.calls ? `${n.calls} call${n.calls === 1 ? "" : "s"}${n.secs >= 0.1 ? ` · ${n.secs.toFixed(1)} s` : ""}` : b.sub}</text>}
          </g>
        );
      })}
    </svg>
  );
}
