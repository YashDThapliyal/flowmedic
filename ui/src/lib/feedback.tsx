// Feedback after approve / reject / escalate / triage: one inline status line, never a modal.
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import type { Tone } from "../ui/kit";

export type Feedback = { tone: Tone; body: ReactNode } | null;
const Ctx = createContext<{ feedback: Feedback; say: (f: Feedback) => void } | null>(null);

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [feedback, setFeedback] = useState<Feedback>(null);
  const say = useCallback((f: Feedback) => setFeedback(f), []);
  return <Ctx.Provider value={{ feedback, say }}>{children}</Ctx.Provider>;
}

export function useFeedback(): { feedback: Feedback; say: (f: Feedback) => void } {
  return useContext(Ctx) || { feedback: null, say: () => undefined };
}
