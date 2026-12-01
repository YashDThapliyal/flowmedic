// The queue's status vocabulary (DESIGN_SPEC "Status vocabulary"), derived from one queue row.
// Agent-verified and engineer-approved never look the same: amber "ready to review" vs green
// "Approved by you". Recorded benchmark runs are replays, so they never claim to be reviewable.
import type { QueueRow } from "./api";
import type { Tone } from "../ui/kit";

export type Inbox = "review" | "input" | "investigating" | "notrepro" | "approved";
export type Status = { key: Inbox | "rejected" | "stopped" | "waived" | "recorded"; label: string; tone: Tone; needsYou: boolean };

export const INBOXES: { key: Inbox; label: string; tone: Tone }[] = [
  { key: "review", label: "Review", tone: "warn" },
  { key: "input", label: "Needs input", tone: "warn" },
  { key: "investigating", label: "Investigating", tone: "acc" },
  { key: "notrepro", label: "Not reproduced", tone: "muted" },
  { key: "approved", label: "Approved", tone: "ok" },
];

const RECORDED: Record<string, string> = {
  fixed: "Recorded run · fix verified",
  unverified: "Recorded run · not verified",
  not_fixed: "Recorded run · not fixed",
  invalid_patch: "Recorded run · patch did not apply",
  rejected: "Recorded run · rejected",
};

export function statusOf(r: Pick<QueueRow, "outcome" | "live_state" | "decision" | "action" | "verified" | "waived">): Status {
  if (r.live_state === "awaiting_review")
    return { key: "review", label: "Verified fix · ready to review", tone: "warn", needsYou: true };
  if (r.live_state === "investigating") return { key: "investigating", label: "Investigating now", tone: "acc", needsYou: false };
  if (r.decision === "approve") return { key: "approved", label: "Approved by you", tone: "ok", needsYou: false };
  if (r.decision === "reject") return { key: "rejected", label: "Rejected by you", tone: "muted", needsYou: false };
  if (r.waived) return { key: "waived", label: "Waived", tone: "muted", needsYou: false };
  if (r.decision === "escalate" || r.outcome === "escalated" || r.action === "escalate")
    return { key: "input", label: "Needs your input", tone: "warn", needsYou: true };
  if (r.outcome === "no_failure") return { key: "notrepro", label: "Couldn’t reproduce", tone: "muted", needsYou: false };
  if (r.live_state === "interrupted") return { key: "stopped", label: "Stopped before review", tone: "muted", needsYou: false };
  return { key: "recorded", label: RECORDED[r.outcome] || `Recorded run · ${r.outcome.replace(/_/g, " ")}`, tone: "muted", needsYou: false };
}

export function inboxCounts(rows: QueueRow[]): Record<Inbox, number> {
  const out: Record<Inbox, number> = { review: 0, input: 0, investigating: 0, notrepro: 0, approved: 0 };
  for (const r of rows) {
    const k = statusOf(r).key;
    if (k in out) out[k as Inbox] += 1;
  }
  return out;
}
