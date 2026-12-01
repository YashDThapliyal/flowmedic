import { describe, expect, it } from "vitest";
import { clock, currentStage, evidenceSoFar, failedAttempts, nowLine, runStart } from "./live";
import type { AgentEvent } from "./api";

const ev = (type: string, t: number, rest: Record<string, unknown> = {}): AgentEvent => ({ type, t, ...rest });

describe("live run state", () => {
  const events = [
    ev("node_start", 0, { node: "run_checks", attempt: 0 }),
    ev("node_start", 5, { node: "investigate", attempt: 1 }),
    ev("tool_call", 6, { tool: "grep_design", args: { pattern: "mulh" } }),
    ev("tool_result", 6.1, { tool: "grep_design", ok: true, summary: "3 hits" }),
    ev("tool_call", 9, { tool: "probe_signals", args: { signals: ["instr_rs1_signed", "pcpi_rd", "x"], start_cycle: 3130, end_cycle: 3152 } }),
  ];
  it("finds the stage and attempt from the last node", () => {
    expect(currentStage(events)).toEqual({ stage: "Investigate", attempt: 2 });
  });
  it("describes the running tool call in plain words with code spans", () => {
    expect(nowLine(events)).toEqual([{ text: "Probing " }, { text: "instr_rs1_signed", code: true }, { text: " and " },
      { text: "pcpi_rd", code: true }, { text: " around cycle 3141" }]);
  });
  it("lists finished results and the one still waiting", () => {
    expect(evidenceSoFar(events)).toEqual([
      { n: 1, tool: "grep_design", text: "3 hits", t: 6.1, pending: false },
      { n: 2, tool: "probe_signals", text: "", t: 9, pending: true },
    ]);
  });
  it("reports verification that bounced back", () => {
    const bounced = [ev("node_start", 1, { node: "verify", attempt: 0 }), ev("verify", 2, { ok: false, results: { failed_tests: ["test_mulh"] } })];
    expect(failedAttempts(bounced)).toEqual([{ attempt: 1, summary: "test_mulh still failed" }]);
  });
  it("formats time and parses the start time from the run id", () => {
    expect(clock(41)).toBe("0:41");
    expect(runStart("rv32_soc_bug_019-20261126-061200-ab12")?.getHours()).toBe(6);
  });
});
