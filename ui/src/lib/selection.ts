// The shared selection model: case → evidence item → signal → cycle → file:line (+ log line).
// It lives in the URL of /run/:runId, so Back restores the previous position, permalinks work,
// and layout changes (panels, focus) can never lose it. Selecting evidence pushes a history entry;
// small moves (cursor nudges) replace it.
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import type { EvidenceItem } from "./api";

export type Tab = "evidence" | "source" | "diff" | "waveform" | "graph" | "logs";
export const TABS: { value: Tab; label: string }[] = [
  { value: "evidence", label: "Evidence" }, { value: "source", label: "Source" }, { value: "diff", label: "Diff" },
  { value: "waveform", label: "Waveform" }, { value: "graph", label: "Graph" }, { value: "logs", label: "Logs" },
];

export type Selection = {
  tab: Tab; ev: number | null; sig: string; cyc: number | null; file: string; line: number | null;
  rev: "base" | "fix"; log: string; lline: number | null;
};

const num = (v: string | null): number | null => (v !== null && v !== "" && Number.isFinite(Number(v)) ? Number(v) : null);

export function parseSelection(p: URLSearchParams): Selection {
  const tab = (p.get("tab") || "evidence") as Tab;
  return {
    tab: TABS.some((t) => t.value === tab) ? tab : "evidence",
    ev: num(p.get("ev")), sig: p.get("sig") || "", cyc: num(p.get("cyc")), file: p.get("file") || "",
    line: num(p.get("line")), rev: p.get("rev") === "fix" ? "fix" : "base", log: p.get("log") || "", lline: num(p.get("lline")),
  };
}

const KEYS: Record<keyof Selection, string> = { tab: "tab", ev: "ev", sig: "sig", cyc: "cyc", file: "file", line: "line", rev: "rev", log: "log", lline: "lline" };

export function applyPatch(p: URLSearchParams, patch: Partial<Selection>): URLSearchParams {
  const next = new URLSearchParams(p);
  for (const [k, v] of Object.entries(patch) as [keyof Selection, unknown][]) {
    if (v === null || v === undefined || v === "" || (k === "rev" && v === "base") || (k === "tab" && v === "evidence")) next.delete(KEYS[k]);
    else next.set(KEYS[k], String(v));
  }
  return next;
}

/** What selecting an evidence item points every view at. Fields it does not name stay as they
 *  were, so moving from the waveform to source keeps the cycle, and Original/With Fix keeps the line. */
export function evidencePatch(item: EvidenceItem, originCycle?: number | null): Partial<Selection> {
  const patch: Partial<Selection> = { ev: item.n };
  if (item.signal) patch.sig = item.signal;
  const cycle = item.divergence && originCycle ? originCycle : item.cycle ?? item.checked_at;
  if (cycle !== undefined && cycle !== null) patch.cyc = cycle;
  if (item.file) { patch.file = item.file; patch.line = item.line ?? null; }
  if (item.log) { patch.log = item.log; patch.lline = item.log_line ?? null; }
  return patch;
}

export function useSelection(): [Selection, (patch: Partial<Selection>, opts?: { push?: boolean }) => void] {
  const [params, setParams] = useSearchParams();
  const sel = useMemo(() => parseSelection(params), [params]);
  const set = useCallback((patch: Partial<Selection>, opts: { push?: boolean } = {}) => {
    setParams((p) => applyPatch(p, patch), { replace: !opts.push });
  }, [setParams]);
  return [sel, set];
}
