import { describe, expect, it } from "vitest";
import { approveState } from "./gate";
import type { GateItem } from "./api";

const items = (repro: GateItem["status"], verify: GateItem["status"], tb: GateItem["status"] = "ok"): GateItem[] => [
  { key: "repro", label: "", status: repro, detail: "" },
  { key: "verify", label: "", status: verify, detail: "" },
  { key: "tb", label: "", status: tb, detail: "" },
];

describe("review gate", () => {
  it("enables approve only when reproduced, verified and awaiting review", () => {
    expect(approveState({ replay: false, awaitingReview: true, items: items("ok", "ok") }).canApprove).toBe(true);
    expect(approveState({ replay: false, awaitingReview: true, items: items("ok", "pending") })).toEqual({
      canApprove: false, reason: "Unlocks when verification passes on every seed" });
    expect(approveState({ replay: false, awaitingReview: true, items: items("pending", "ok") }).canApprove).toBe(false);
    expect(approveState({ replay: false, awaitingReview: false, items: items("ok", "ok") }).canApprove).toBe(false);
    expect(approveState({ replay: false, awaitingReview: true, items: items("ok", "ok", "fail") }).canApprove).toBe(false);
  });

  it("replay always disables approve, with the reason shown", () => {
    const d = approveState({ replay: true, awaitingReview: true, items: items("ok", "ok") });
    expect(d.canApprove).toBe(false);
    expect(d.reason).toMatch(/Replays are read-only/);
  });
});
