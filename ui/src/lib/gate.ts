// Review gate logic: when "Approve → create branch" is enabled, and why not otherwise.
import type { GateItem } from "./api";

export type GateInput = {
  replay: boolean;
  awaitingReview: boolean;
  items: GateItem[];
};

export type GateDecision = { canApprove: boolean; reason: string };

export function approveState(g: GateInput): GateDecision {
  if (g.replay) return { canApprove: false, reason: "Replays are read-only: approval is disabled" };
  if (!g.awaitingReview) return { canApprove: false, reason: "Unlocks when the run reaches review" };
  const repro = g.items.find((i) => i.key === "repro");
  if (!repro || repro.status !== "ok") return { canApprove: false, reason: "Unlocks when the failure is reproduced" };
  const verify = g.items.find((i) => i.key === "verify");
  if (!verify || verify.status !== "ok") return { canApprove: false, reason: "Unlocks when verification passes on every seed" };
  if (g.items.some((i) => i.key === "tb" && i.status === "fail"))
    return { canApprove: false, reason: "A testbench change was attempted" };
  return { canApprove: true, reason: "" };
}
