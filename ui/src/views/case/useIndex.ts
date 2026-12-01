// Files and signals of the open case for ⌘K (loaded once per run).
import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import type { CaseIndex } from "../../lib/caseIndex";

export function useIndexFor(runId: string, caseId: string, openFile: (f: string) => void, openSignal: (s: string) => void): CaseIndex | null {
  const [data, setData] = useState<{ files: string[]; signals: { name: string; module: string }[] } | null>(null);
  useEffect(() => {
    let live = true;
    setData(null);
    if (runId) api.index(runId).then((d) => { if (live) setData(d); }).catch(() => { if (live) setData({ files: [], signals: [] }); });
    return () => { live = false; };
  }, [runId]);
  return useMemo(() => (data ? { caseId, files: data.files, signals: data.signals, openFile, openSignal } : null),
    [data, caseId]); // eslint-disable-line react-hooks/exhaustive-deps
}
