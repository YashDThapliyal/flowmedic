// Guided demo mode (Shift+D or /demo): a scripted walkthrough defined in public/demo-script.json.
// A small step indicator and caption; → / ← move between steps, Esc leaves. All steps are replays.
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight, X } from "lucide-react";

type Step = { path: string; caption: string };
type Ctx = { active: boolean; start: () => void };
const DemoCtx = createContext<Ctx>({ active: false, start: () => {} });
export const useDemo = () => useContext(DemoCtx);

export function DemoProvider({ children }: { children: ReactNode }) {
  const [steps, setSteps] = useState<Step[]>([]);
  const [index, setIndex] = useState(-1);
  const navigate = useNavigate();
  const loc = useLocation();
  const active = index >= 0 && steps.length > 0;

  const start = useCallback(() => {
    fetch("/demo-script.json").then((r) => r.json()).then((d) => { setSteps(d.steps); setIndex(0); });
  }, []);
  useEffect(() => { if (loc.pathname === "/demo" && !active) start(); }, [loc.pathname, active, start]);
  useEffect(() => { if (active) navigate(steps[index].path); }, [index, active]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.closest("input, textarea, select, [contenteditable], .cm-editor");
      if (e.shiftKey && e.key.toLowerCase() === "d" && !typing) { e.preventDefault(); if (active) setIndex(-1); else start(); return; }
      if (!active || typing) return;
      if (e.key === "ArrowRight") { e.preventDefault(); setIndex((i) => Math.min(steps.length - 1, i + 1)); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); setIndex((i) => Math.max(0, i - 1)); }
      else if (e.key === "Escape") setIndex(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, steps.length, start]);

  return (
    <DemoCtx.Provider value={{ active, start }}>
      {children}
      {active && (
        <div role="region" aria-label="Guided demo" data-testid="demo-bar"
             className="fixed bottom-4 left-4 z-40 flex w-[min(600px,46vw)] items-center gap-3 rounded-[12px] border border-sep bg-bg px-4 py-3 backdrop-blur-md"
             style={{ boxShadow: "var(--shadow-float)" }}>
          <span className="t-caption tnum shrink-0 font-semibold text-label-2" data-testid="demo-step">{index + 1} / {steps.length}</span>
          <p className="t-readable min-w-0 flex-1" aria-live="polite">{steps[index].caption}</p>
          <button type="button" aria-label="Previous step (←)" disabled={index === 0} onClick={() => setIndex(index - 1)}
                  className="inline-flex size-7 items-center justify-center rounded-[6px] text-label-2 hover:bg-bg-2 disabled:opacity-40"><ChevronLeft size={16} /></button>
          <button type="button" aria-label="Next step (→)" disabled={index === steps.length - 1} onClick={() => setIndex(index + 1)}
                  className="inline-flex size-7 items-center justify-center rounded-[6px] text-label-2 hover:bg-bg-2 disabled:opacity-40"><ChevronRight size={16} /></button>
          <button type="button" aria-label="Leave the demo (Esc)" onClick={() => setIndex(-1)}
                  className="inline-flex size-7 items-center justify-center rounded-[6px] text-label-2 hover:bg-bg-2"><X size={16} /></button>
        </div>
      )}
    </DemoCtx.Provider>
  );
}
