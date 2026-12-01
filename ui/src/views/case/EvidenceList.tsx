// The Evidence tab: numbered evidence. The selected item expands to show its proof in place
// (a waveform strip at the first wrong value, a source excerpt, or the log line) with buttons that
// open the same signal, cycle and line in the full views.
import { useEffect, useState } from "react";
import { Activity, Code2, ExternalLink, FileText, Lightbulb, Share2, Wrench } from "lucide-react";
import { api, type EvidenceItem, type RunView } from "../../lib/api";
import type { OriginState } from "../../lib/origin";
import { Button, EvidenceBadge, Inline, Unavailable } from "../../ui/kit";
import { useWave, Waveform } from "./Waveform";

const KIND: Record<EvidenceItem["kind"], { icon: typeof FileText; label: string }> = {
  log: { icon: FileText, label: "Test log" },
  waveform: { icon: Activity, label: "Signal divergence" },
  source: { icon: Code2, label: "Source" },
  fact: { icon: Lightbulb, label: "Finding" },
  repair: { icon: Wrench, label: "Repair" },
};

export type EvidenceActions = {
  select: (item: EvidenceItem) => void;
  openWaveform: (item: EvidenceItem) => void;
  openSource: (file: string, line?: number | null) => void;
  openLog: (name: string, line?: number | null) => void;
  openDiff: () => void;
  openGraph: () => void;
};

export function EvidenceList({ view, items, selected, origin, docker, actions }:
  { view: RunView; items: EvidenceItem[]; selected: number | null; origin: OriginState; docker: boolean | null; actions: EvidenceActions }) {
  const source = items.find((i) => i.kind === "source" && i.file === view.record.diagnosis?.file) || items.find((i) => i.kind === "source");
  return (
    <ol className="flex flex-col gap-1" aria-label="Evidence">
      {items.map((item) => {
        const on = item.n === selected;
        const K = KIND[item.kind];
        return (
          <li key={item.n} className={`rounded-[10px] ${on ? "bg-acc-bg shadow-[0_0_0_1.5px_var(--fm-acc)]" : ""}`}>
            <div onClick={() => actions.select(item)}
                 className={`flex w-full cursor-default gap-3 rounded-[10px] px-4 py-3 text-left ${on ? "" : "hover:bg-fill"}`}>
              <span className="mt-[1px]"><EvidenceBadge n={item.n} selected={on} size={20} /></span>
              <span className="min-w-0 flex-1">
                <button type="button" aria-expanded={on} onClick={(e) => { e.stopPropagation(); actions.select(item); }}
                        className="block text-left text-[14.5px] leading-[1.45] text-t1"><Inline text={item.text} /></button>
                <span className={`mt-1 flex items-center gap-1.5 text-[12.5px] ${on ? "text-t2" : "text-t3"}`}>
                  <K.icon size={13} strokeWidth={1.8} aria-hidden="true" />{K.label}
                  <span aria-hidden="true">·</span>
                  <MetaLink item={item} actions={actions} origin={origin} onTint={on} />
                </span>
              </span>
            </div>
            {on && (
              <div className="px-4 pb-4 pl-[52px]">
                <Proof item={item} view={view} origin={origin} docker={docker} />
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  {(item.kind === "waveform" || item.signal) && (
                    <Button onClick={() => actions.openWaveform(item)}><ExternalLink size={13} aria-hidden="true" />Open in Waveform</Button>
                  )}
                  {(item.file || source?.file) && item.kind !== "repair" && (
                    <Button onClick={() => actions.openSource(item.file || source!.file!, item.file ? item.line : source!.line)}>
                      <Code2 size={13} aria-hidden="true" />Go to Line {item.file ? item.line : source!.line}
                    </Button>
                  )}
                  {item.log && <Button onClick={() => actions.openLog(item.log!, item.log_line)}><FileText size={13} aria-hidden="true" />Open Log</Button>}
                  {item.kind === "repair" && <Button onClick={actions.openDiff}><Wrench size={13} aria-hidden="true" />Review Fix</Button>}
                  {(item.kind === "waveform" || item.kind === "source") && (
                    <Button onClick={actions.openGraph}><Share2 size={13} aria-hidden="true" />Trace Driver</Button>
                  )}
                  {(item.kind === "waveform" || item.cycle !== undefined) && (
                    <span className="ml-auto text-[12px] text-t2">Same cycle opens in every view</span>
                  )}
                </div>
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function MetaLink({ item, actions, origin, onTint = false }: { item: EvidenceItem; actions: EvidenceActions; origin: OriginState; onTint?: boolean }) {
  const L = ({ onClick, children }: { onClick: () => void; children: React.ReactNode }) => (
    <button type="button" className={onTint ? "text-t1 underline" : "text-acc hover:underline"} onClick={(e) => { e.stopPropagation(); onClick(); }}>{children}</button>
  );
  if (item.log) return <L onClick={() => actions.openLog(item.log!, item.log_line)}>{item.log}{item.log_line ? `, line ${item.log_line}` : ""}</L>;
  if (item.kind === "waveform") {
    return <L onClick={() => actions.openWaveform(item)}>
      {item.divergence && origin.status === "found" ? `Waveform · first wrong at ${origin.cycle}` : "Waveform"}</L>;
  }
  if (item.file) return <L onClick={() => actions.openSource(item.file!, item.line)}>{item.file.split("/").pop()}{item.line ? `:${item.line}` : ""}</L>;
  if (item.kind === "repair") return <L onClick={actions.openDiff}>Diff</L>;
  return <span>from the agent's diagnosis</span>;
}

function Proof({ item, view, origin, docker }: { item: EvidenceItem; view: RunView; origin: OriginState; docker: boolean | null }) {
  if (item.kind === "waveform" || (item.signal && item.cycle !== undefined && item.kind !== "log")) {
    return <MiniWave item={item} view={view} origin={origin} docker={docker} />;
  }
  if (item.kind === "source" && item.file) return <Excerpt runId={view.run_id} file={item.file} line={item.line || 1} />;
  if (item.kind === "log" && item.log) return <LogExcerpt runId={view.run_id} name={item.log} line={item.log_line || 1} />;
  return null;
}

function MiniWave({ item, view, origin, docker }: { item: EvidenceItem; view: RunView; origin: OriginState; docker: boolean | null }) {
  const center = item.divergence ? (origin.status === "found" ? origin.cycle! : null) : item.cycle ?? null;
  const probed = (view.probes[0]?.signals || []).filter((s) => s !== item.signal).slice(0, 2);
  const signals = [item.signal!, ...probed];
  const start = Math.max(0, (center ?? 0) - 6);
  const end = (center ?? 0) + 6;
  const wave = useWave(view.run_id, signals, start, end, "base", center !== null && docker !== false);
  if (docker === false) return <Unavailable title="Waveform unavailable." body={<>Start Docker to trace <span className="mono">{item.signal}</span>. Evidence, source and logs work offline.</>} />;
  if (item.divergence && origin.status === "loading") return <div className="skeleton h-[140px]" aria-label="Tracing the first wrong value" />;
  if (item.divergence && origin.status !== "found") {
    return <Unavailable title="First wrong value not found." body={origin.reason || "The re-simulation did not reach it."} />;
  }
  if (wave.status === "error") return <Unavailable title="Waveform unavailable." body={wave.error} onRetry={wave.retry} />;
  if (!wave.data) return <div className="skeleton h-[140px]" />;
  return (
    <Waveform compact data={wave.data} start={start} end={end} selected={item.signal!} cursor={center} firstWrong={item.divergence ? center : null}
              wrongSignal={item.divergence ? item.signal : undefined} wrongValue={item.observed}
              badges={center !== null ? [{ n: item.n, signal: item.signal!, cycle: center, selected: true }] : []} />
  );
}

const textCache = new Map<string, string>();
function useText(key: string, load: () => Promise<string>): string | null {
  const [text, setText] = useState<string | null>(textCache.get(key) ?? null);
  useEffect(() => {
    if (textCache.has(key)) { setText(textCache.get(key)!); return; }
    let live = true;
    load().then((t) => { textCache.set(key, t); if (live) setText(t); }).catch(() => { if (live) setText(""); });
    return () => { live = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return text;
}

function Excerpt({ runId, file, line }: { runId: string; file: string; line: number }) {
  const text = useText(`${runId}|${file}|base`, () => api.file(runId, file, "base").then((r) => r.text));
  if (text === null) return <div className="skeleton h-[120px]" />;
  if (!text) return <div className="text-[12.5px] text-t3">This file is not in the run's working copy.</div>;
  const lines = text.split("\n");
  const from = Math.max(1, line - 3);
  const to = Math.min(lines.length, line + 3);
  return (
    <pre className="mono overflow-x-auto rounded-[8px] border border-sep bg-code py-2 text-[12.5px] leading-[1.75]">
      {lines.slice(from - 1, to).map((l, i) => (
        <div key={i} className={`flex ${from + i === line ? "bg-hl" : ""}`}>
          <span className="w-14 shrink-0 select-none pr-3 text-right text-gutter num">{from + i}</span><span className="pr-4">{l || " "}</span>
        </div>
      ))}
    </pre>
  );
}

function LogExcerpt({ runId, name, line }: { runId: string; name: string; line: number }) {
  const text = useText(`${runId}|log|${name}`, () => api.log(runId, name).then((r) => r.text));
  if (text === null) return <div className="skeleton h-[80px]" />;
  const lines = text.split("\n");
  const from = Math.max(1, line - 2);
  const to = Math.min(lines.length, line + 2);
  return (
    <pre className="mono overflow-x-auto rounded-[8px] border border-sep bg-code py-2 text-[12px] leading-[1.7]">
      {lines.slice(from - 1, to).map((l, i) => (
        <div key={i} className={`flex ${from + i === line ? "bg-bad-bg text-t1" : "text-t2"}`}>
          <span className="w-12 shrink-0 select-none pr-3 text-right text-gutter num">{from + i}</span><span className="pr-4">{l || " "}</span>
        </div>
      ))}
    </pre>
  );
}
