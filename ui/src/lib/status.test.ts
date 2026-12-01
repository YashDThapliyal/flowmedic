import { describe, expect, it } from "vitest";
import { inboxCounts, statusOf } from "./status";
import type { QueueRow } from "./api";

const row = (p: Partial<QueueRow>): QueueRow => ({
  case_id: "c", split: "dev", design: "fifo", tier: "normal", run_id: "r", outcome: "fixed", model: "m", confidence: "high",
  stage: "sim", signature: "s", first_seen: 0, last_run: 0, runs: 1, owner: "", tag: "NEW", age_s: 0,
  condition: "full", title: "t", action: "fix", escalation: "", verified: true, decision: "", live_state: "", ...p,
});

describe("statusOf", () => {
  it("only a live run waiting at review is ready to review", () => {
    expect(statusOf(row({ live_state: "awaiting_review" })).label).toBe("Verified fix · ready to review");
    expect(statusOf(row({})).label).toBe("Recorded run · fix verified");
    expect(statusOf(row({})).needsYou).toBe(false);
  });
  it("engineer approval is green and distinct from agent verification", () => {
    const s = statusOf(row({ decision: "approve" }));
    expect(s.label).toBe("Approved by you");
    expect(s.tone).toBe("ok");
    expect(statusOf(row({ live_state: "awaiting_review" })).tone).toBe("warn");
  });
  it("escalations need input unless waived; no failure means not reproduced", () => {
    expect(statusOf(row({ action: "escalate" })).key).toBe("input");
    expect(statusOf(row({ action: "escalate", waived: "intended" })).key).toBe("waived");
    expect(statusOf(row({ outcome: "no_failure" })).label).toBe("Couldn’t reproduce");
    expect(statusOf(row({ outcome: "running", live_state: "investigating" })).label).toBe("Investigating now");
  });
  it("counts each inbox", () => {
    const c = inboxCounts([row({ live_state: "awaiting_review" }), row({ action: "escalate" }), row({ decision: "approve" }), row({})]);
    expect(c).toEqual({ review: 1, input: 1, investigating: 0, notrepro: 0, approved: 1 });
  });
});
