// The inline status line under the queue after approve / reject / escalate / triage.
import { Check } from "lucide-react";
import { useFeedback } from "../../lib/feedback";

export function FeedbackLine() {
  const { feedback, say } = useFeedback();
  if (!feedback) return null;
  const bg = feedback.tone === "ok" ? "bg-ok-bg" : feedback.tone === "bad" ? "bg-bad-bg" : feedback.tone === "warn" ? "bg-warn-bg" : feedback.tone === "acc" ? "bg-acc-bg" : "bg-fill";
  return (
    <div role="status" className={`mx-3 mb-3 flex items-start gap-2 rounded-[8px] px-3 py-[9px] text-[12px] ${bg}`}>
      {feedback.tone === "ok" && <Check size={14} strokeWidth={2.4} className="mt-px shrink-0 text-ok" aria-hidden="true" />}
      <span className="flex-1">{feedback.body}</span>
      <button type="button" aria-label="Dismiss" onClick={() => say(null)} className="text-t3 hover:text-t1">×</button>
    </div>
  );
}
