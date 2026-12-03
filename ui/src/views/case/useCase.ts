// Loads one run's view and evidence, and keeps a live run's view fresh while it streams.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Evidence, type RunView } from "../../lib/api";

export type CaseData = { view: RunView | null; evidence: Evidence | null; error: string; reload: () => void };

const viewCache = new Map<string, { view: RunView; evidence: Evidence | null }>();

export function useCase(runId: string | undefined): CaseData {
  const cached = runId ? viewCache.get(runId) : undefined;
  const [view, setView] = useState<RunView | null>(cached?.view || null);
  const [evidence, setEvidence] = useState<Evidence | null>(cached?.evidence || null);
  const [error, setError] = useState("");
  const [nonce, setNonce] = useState(0);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const shown = useRef(runId);                   // the run on screen; a reload of the same run keeps it there

  useEffect(() => {
    if (!runId) return;
    let live = true;
    if (shown.current !== runId) {               // another run: show its cached copy (or nothing) while it loads
      shown.current = runId;
      const hit = viewCache.get(runId);
      setView(hit?.view || null);
      setEvidence(hit?.evidence || null);
    }
    setError("");
    Promise.all([api.run(runId), api.evidence(runId).catch(() => null)])
      .then(([v, ev]) => {
        if (!live) return;
        if (!v.live) viewCache.set(runId, { view: v, evidence: ev });
        setView(v);
        setEvidence(ev);
      })
      .catch((e: unknown) => { if (live) setError(e instanceof Error ? e.message : String(e)); });
    return () => { live = false; };
  }, [runId, nonce]);

  return { view, evidence, error, reload };
}
