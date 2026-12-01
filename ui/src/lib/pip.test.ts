import { describe, expect, it } from "vitest";
import { DWELL_MS, initialPip, pipAt, pipReducer, target } from "./pip";

const ev = (type: string, extra: Record<string, unknown> = {}) => ({ type, t: 0, ...extra });

describe("Pip reducer", () => {
  it("maps tools and nodes to the 8 activity states", () => {
    expect(target(ev("tool_call", { tool: "read_file", args: { path: "rtl/a.v" } }))?.mode).toBe("reading");
    expect(target(ev("tool_call", { tool: "query_design_graph", args: {} }))?.mode).toBe("reading");
    expect(target(ev("tool_call", { tool: "run_sim", args: {} }))?.mode).toBe("running");
    expect(target(ev("tool_call", { tool: "probe_signals", args: { signals: ["a"] } }))?.mode).toBe("probing");
    expect(target(ev("node_start", { node: "diagnose" }))?.mode).toBe("thinking");
    expect(target(ev("node_start", { node: "propose_fix" }))?.mode).toBe("thinking");
    expect(target(ev("node_start", { node: "human_review" }))?.mode).toBe("needs_you");
    expect(target(ev("done", { outcome: "escalated" }))?.mode).toBe("escalated");
    expect(target(ev("verify", { ok: true, seeds: [{ ok: true }, { ok: true }, { ok: true }] }))?.detail).toBe("Checks pass on 3 of 3 seeds");
    expect(target(ev("verify", { ok: false }))?.mode).toBe("fail");
  });

  it("holds each state for the minimum dwell and coalesces bursts", () => {
    let s = pipReducer(initialPip, { type: "event", ev: ev("tool_call", { tool: "run_sim", args: {} }), now: 1000 });
    expect(s.mode).toBe("running");
    s = pipReducer(s, { type: "event", ev: ev("tool_call", { tool: "read_file", args: { path: "a" } }), now: 1100 });
    s = pipReducer(s, { type: "event", ev: ev("tool_call", { tool: "read_file", args: { path: "b" } }), now: 1150 });
    expect(s.mode).toBe("running"); // too soon: waits
    expect(s.pending?.detail).toBe("Reading b"); // the burst of reads coalesces to the latest
    s = pipReducer(s, { type: "tick", now: 1000 + DWELL_MS - 1 });
    expect(s.mode).toBe("running");
    s = pipReducer(s, { type: "tick", now: 1000 + DWELL_MS });
    expect(s.mode).toBe("reading");
    expect(s.pending).toBeNull();
  });

  it("confidence never changes the face", () => {
    const low = pipAt([ev("node_start", { node: "diagnose" }), ev("diagnosis", { diagnosis: { confidence: "low" } })]);
    const high = pipAt([ev("node_start", { node: "diagnose" }), ev("diagnosis", { diagnosis: { confidence: "high" } })]);
    expect(low).toEqual(high);
  });

  it("announces node changes, not every tool call", () => {
    const s = pipAt([ev("node_start", { node: "investigate" }), ev("tool_call", { tool: "read_file", args: { path: "x" } })]);
    expect(s.headline).toBe("Investigating the failure");
    expect(s.detail).toBe("Reading x");
  });
});
