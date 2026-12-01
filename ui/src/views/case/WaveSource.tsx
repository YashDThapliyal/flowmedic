// 03 Waveform + Source: "Where did it diverge, and why?" The focal point is the first-wrong-value
// marker. Following bar · waveform (zoom, edges, Original/With Fix) · source with evidence badges ·
// driver path. Every control reads and writes the shared selection, so the cycle and line carry
// across views and Back restores the previous position.
import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { api, type Evidence, type GraphCone, type RunView } from "../../lib/api";
import { useLayout } from "../../lib/layout";
import type { OriginState } from "../../lib/origin";
import type { Selection } from "../../lib/selection";
import { Button, Dot, EvidenceBadge, Kbd, Segmented, Skeleton, Unavailable } from "../../ui/kit";
import { SourceView, type Annotation, type LineBadge } from "./SourceView";
import { expand, fmtValue, useWave, Waveform, type Transition } from "./Waveform";

const MAX_SIGNALS = 8;

/** Design-graph node id → simulator signal name: drop the top module, collapse repeated
 *  generate-block segments (the graph's "genblk1.genblk1" is the simulator's "genblk1"). */
export function probeName(id: string): string {
  const parts = id.split(".").slice(1);
  return parts.filter((p, i) => i === 0 || p !== parts[i - 1]).join(".");
}

type Props = {
  view: RunView; evidence: Evidence | null; origin: OriginState; retryOrigin: () => void; docker: boolean | null;
  sel: Selection; setSel: (p: Partial<Selection>, o?: { push?: boolean }) => void;
};

export function WaveSource({ view, evidence, origin, retryOrigin, docker, sel, setSel }: Props) {
  const { panels, toggle } = useLayout();
  const runId = view.run_id;
  const path = evidence?.path;
  const div = path?.divergence || null;
  const [graph, setGraph] = useState<GraphCone | null>(null);
  const [extra, setExtra] = useState<string[]>([]);
  const [bad, setBad] = useState<string[]>([]);
  const [span, setSpan] = useState(16);
  const [tip, setTip] = useState<(Transition & { driver?: { file: string; line: number | null } | null }) | null>(null);
  const [waveH, setWaveH] = useState(380);

  useEffect(() => {
    let live = true;
    api.graph(runId).then((g) => { if (live) setGraph(g); }).catch(() => { if (live) setGraph(null); });
    return () => { live = false; };
  }, [runId]);

  const chain = useMemo(() => {
    if (!graph?.nodes?.length) return [];
    const ids: string[] = [];
    for (const [a, b] of ((graph.path_edges as [string, string][]) || [])) for (const id of [a, b]) if (!ids.includes(id)) ids.push(id);
    const root = graph.root as string | null;
    if (root && !ids.includes(root)) ids.push(root);
    return ids.map((id) => graph.nodes.find((n) => n.id === id)).filter(Boolean) as GraphCone["nodes"];
  }, [graph]);

  const firstWrong = origin.status === "found" && sel.rev === "base" ? origin.cycle! : null;
  const center = sel.cyc ?? (origin.status === "found" ? origin.cycle! : div?.checked_at ?? 0);
  const start = Math.max(0, Math.round(center - span / 2));
  const end = start + span - 1;
  const signals = useMemo(() => {
    const out: string[] = [];
    const add = (s?: string) => { if (s && !out.includes(s) && !bad.includes(s)) out.push(s); };
    chain.forEach((n) => add(probeName(n.id)));
    add(div?.signal);
    (view.probes[0]?.signals || []).slice(0, 2).forEach(add);
    extra.forEach(add);
    add(sel.sig || undefined);
    return out.slice(-MAX_SIGNALS);
  }, [chain, div?.signal, view.probes, extra, sel.sig, bad]);
  const wave = useWave(runId, signals, start, end, sel.rev, docker !== false && signals.length > 0 && (origin.status !== "loading"));

  useEffect(() => {      // drop names the simulator does not know, and retry with the rest
    const m = wave.error.match(/no signal matches \[([^\]]*)\]/);
    if (wave.status === "error" && m) setBad((b) => [...b, ...m[1].split(",").map((x) => x.trim().replace(/^'|'$/g, ""))]);
  }, [wave.status, wave.error]);

  const selected = sel.sig || div?.signal || signals[0] || "";
  const file = sel.file || path?.source?.file || view.record.diagnosis?.file || "";
  const line = sel.line ?? path?.source?.line ?? view.record.diagnosis?.line ?? null;
  const items = evidence?.items || [];
  const item = items.find((i) => i.n === sel.ev) || null;
  const transitions = useMemo(() => {
    if (!wave.data) return [] as number[];
    const col = wave.data.short.indexOf(selected);
    if (col < 0) return [];
    const vals = expand(wave.data, start, end);
    return vals.map((v, i) => (i > 0 && v[col] !== vals[i - 1][col] ? start + i : -1)).filter((c) => c >= 0);
  }, [wave.data, selected, start, end]);
  const prevEdge = transitions.filter((c) => c < center).at(-1);
  const nextEdge = transitions.find((c) => c > center);

  const goDriver = async (signal: string) => {
    try {
      const d = await api.driver(runId, signal);
      if (d.file) setSel({ tab: "source", sig: signal, file: d.file, line: d.line }, { push: true });
    } catch { /* the inline "Not loaded" note in the tooltip covers it */ }
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.metaKey && e.key.toLowerCase() === "j" && selected) { e.preventDefault(); goDriver(selected); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const openTip = (t: Transition) => {
    setSel({ sig: t.signal, cyc: t.cycle });
    setTip({ ...t, driver: undefined });
    api.driver(runId, t.signal).then((d) => setTip((cur) => (cur && cur.signal === t.signal ? { ...cur, driver: d.file ? { file: d.file, line: d.line } : null } : cur)))
      .catch(() => setTip((cur) => (cur && cur.signal === t.signal ? { ...cur, driver: null } : cur)));
  };

  const badgesWave = items.filter((i) => i.signal && (i.divergence ? firstWrong !== null : i.cycle !== undefined))
    .map((i) => ({ n: i.n, signal: i.signal!, cycle: i.divergence ? firstWrong! : i.cycle!, selected: i.n === sel.ev }));
  const chips = [
    item ? <span key="ev" className="inline-flex items-center gap-1.5"><EvidenceBadge n={item.n} selected />Evidence {item.n}</span> : null,
    selected ? <span key="sig" className="mono">{selected.split(".").pop()}</span> : null,
    center !== null ? <span key="cyc" className="num">cycle {center}</span> : null,
    file ? <span key="file" className="mono">{file.split("/").pop()}{line ? `:${line}` : ""}</span> : null,
  ].filter(Boolean);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-[50px] shrink-0 items-center gap-2 border-b border-sep px-5" aria-label="Following">
        <span className="mr-1 text-[12.5px] text-t3">Following</span>
        {chips.map((c, i) => <span key={i} className="inline-flex h-[26px] items-center rounded-[6px] bg-fill px-2.5 text-[13px] text-t1">{c}</span>)}
        <span className="flex-1" />
        <button type="button" onClick={() => toggle("focus")} aria-pressed={panels.focus} className="flex items-center gap-1.5 text-[12.5px] text-t2 hover:text-t1">
          <Kbd>⌃⌘F</Kbd>{panels.focus ? "exit focus layout" : "focus layout"}
        </button>
      </div>

      <section aria-label="Waveform" className="flex shrink-0 flex-col border-b border-sep" style={{ height: waveH }}>
        <div className="flex flex-wrap items-center gap-2 px-5 py-3">
          <h3 className="t-section text-[16px]">Waveform</h3>
          <span className="text-[13px] text-t3">{evidence?.path.failure?.label.replace(/ fails$/, "") || ""}{wave.data ? ` · cycles ${start}–${end}` : ""}{sel.rev === "fix" ? " · with the fix" : ""}</span>
          <span className="flex-1" />
          {div && origin.status === "found" && sel.rev === "base" && (
            <span className="flex items-center gap-1.5 text-[13px] font-medium text-bad"><Dot tone="bad" />First wrong value at {origin.cycle} · test checked at {div.checked_at}</span>
          )}
          {div && origin.status === "loading" && <span className="text-[12.5px] text-t3">Tracing the first wrong value…</span>}
          <div className="flex items-center rounded-[7px] bg-fill p-[2px]">
            <button type="button" aria-label="Zoom out" onClick={() => setSpan((s) => Math.min(400, s * 2))} className="h-[26px] w-7 rounded-[5px] text-t2 hover:text-t1">−</button>
            <button type="button" onClick={() => setSpan(16)} className="h-[26px] rounded-[5px] bg-win px-2.5 text-[13px] font-medium shadow-[0_0_0_0.5px_var(--fm-sepS)]">Fit</button>
            <button type="button" aria-label="Zoom in" onClick={() => setSpan((s) => Math.max(8, Math.round(s / 2)))} className="h-[26px] w-7 rounded-[5px] text-t2 hover:text-t1">+</button>
          </div>
          <Button disabled={prevEdge === undefined} onClick={() => prevEdge !== undefined && setSel({ cyc: prevEdge })}><ChevronLeft size={14} aria-hidden="true" />Edge</Button>
          <Button disabled={nextEdge === undefined} onClick={() => nextEdge !== undefined && setSel({ cyc: nextEdge })}>Edge<ChevronRight size={14} aria-hidden="true" /></Button>
          <Segmented label="Revision" value={sel.rev} onChange={(rev) => setSel({ rev })}
                     options={[{ value: "base", label: "Original" }, { value: "fix", label: "With Fix" }]} />
        </div>
        <div className="relative min-h-0 flex-1 overflow-auto px-5 pb-3" onClick={(e) => { if (e.target === e.currentTarget) setTip(null); }}>
          {docker === false ? (
            <Unavailable title="Waveform unavailable." body={<>Start Docker to trace <span className="mono">{selected}</span>. Evidence, source and logs work offline.</>} onRetry={() => { retryOrigin(); wave.retry(); }} />
          ) : wave.status === "error" && !/no signal matches/.test(wave.error) ? (
            <Unavailable title="Waveform unavailable." body={wave.error} onRetry={wave.retry} />
          ) : !wave.data ? <Skeleton className="h-[220px]" /> : (
            <Waveform data={wave.data} start={start} end={end} selected={selected} cursor={sel.cyc} firstWrong={firstWrong}
                      wrongSignal={div?.signal} wrongValue={div?.observed} badges={badgesWave}
                      onSelectSignal={(s) => setSel({ sig: s })} onTransition={openTip} />
          )}
          {tip && wave.data && (
            <TransitionTip tip={tip} data={wave.data} start={start} onClose={() => setTip(null)}
                           onDriver={() => tip.driver && setSel({ tab: "source", sig: tip.signal, file: tip.driver.file, line: tip.driver.line }, { push: true })} />
          )}
        </div>
      </section>
      <HSplitter value={waveH} onDrag={(dy) => setWaveH((h) => Math.min(640, Math.max(180, h + dy)))} />

      <div className="flex min-h-0 flex-1">
        <section aria-label="Source" className="flex min-w-0 flex-1 flex-col">
          <div className="flex items-center gap-2 border-b border-sep px-5 py-2.5">
            <span className="mono text-[13.5px] font-semibold">{file || "No file"}</span>
            <span className="text-[13px] text-t3">{moduleOf(chain, file, line)}{line ? ` · line ${line}` : ""}</span>
            <span className="flex-1" />
            <Segmented label="Source revision" value={sel.rev} onChange={(rev) => setSel({ rev })}
                       options={[{ value: "base", label: "Original" }, { value: "fix", label: "With Fix" }]} />
          </div>
          <div className="min-h-0 flex-1">
            {file ? <Source runId={runId} file={file} line={line} rev={sel.rev} evidence={evidence} selectedEv={sel.ev}
                            onNote={(n) => { const it = items.find((i) => i.n === n); if (it) setSel({ ev: n }, { push: true }); }} />
              : <div className="p-6 text-[13px] text-t3">No source location for this run.</div>}
          </div>
        </section>
        <DriverPath chain={chain} evidence={evidence} selectedSig={selected} selectedEv={sel.ev} graphLoaded={graph !== null}
                    onPick={(sig, src) => {
                      setExtra((x) => (x.includes(sig) ? x : [...x, sig]));
                      const [f, l] = src.split(":");
                      setSel({ sig, ...(f ? { file: f, line: Number(l) || null } : {}) }, { push: true });
                    }} />
      </div>
    </div>
  );
}

function moduleOf(chain: GraphCone["nodes"], file: string, line: number | null): string {
  const hit = chain.find((n) => n.src === `${file}:${line}`) || chain.find((n) => String(n.src || "").startsWith(`${file}:`));
  return hit?.module ? String(hit.module) : "";
}

function Source({ runId, file, line, rev, evidence, selectedEv, onNote }:
  { runId: string; file: string; line: number | null; rev: "base" | "fix"; evidence: Evidence | null; selectedEv: number | null; onNote: (n: number) => void }) {
  const [text, setText] = useState<string | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    setText(null);
    setErr("");
    api.file(runId, file, rev).then((r) => { if (live) setText(r.text); }).catch((e: unknown) => { if (live) setErr(e instanceof Error ? e.message : String(e)); });
    return () => { live = false; };
  }, [runId, file, rev]);
  const items = evidence?.items || [];
  const badges: LineBadge[] = items.filter((i) => i.file === file && i.line).map((i) => ({ line: i.line!, n: i.n, selected: i.n === selectedEv }));
  const noteItem = items.find((i) => i.n === selectedEv && i.file === file && i.line) || items.find((i) => i.file === file && i.line === line);
  const notes: Annotation[] = noteItem ? [{ line: noteItem.line!, n: noteItem.n, text: noteItem.text.length > 180 ? `${noteItem.text.slice(0, 177)}…` : noteItem.text }] : [];
  if (err) return <div className="p-6"><Unavailable title="Source not loaded." body={err} /></div>;
  if (text === null) return <div className="p-5"><Skeleton className="h-64" /></div>;
  return <SourceView text={text} line={line} badges={badges} notes={notes} onNote={onNote} />;
}

function DriverPath({ chain, evidence, selectedSig, selectedEv, graphLoaded, onPick }: {
  chain: GraphCone["nodes"]; evidence: Evidence | null; selectedSig: string; selectedEv: number | null; graphLoaded: boolean;
  onPick: (sig: string, src: string) => void;
}) {
  const from = chain[0] ? String(chain[0].short || chain[0].label) : "";
  return (
    <aside aria-label="Driver path" className="flex w-[300px] shrink-0 flex-col gap-2 overflow-auto border-l border-sep bg-panel px-4 py-3">
      <div className="mb-1 flex items-baseline gap-2"><h3 className="t-section">Driver path</h3>{from && <span className="text-[12.5px] text-t3">from {from}</span>}</div>
      {!graphLoaded && <Skeleton className="h-40" />}
      {graphLoaded && !chain.length && <div className="text-[12.5px] leading-relaxed text-t3">Not loaded: the design graph has no driver path for this run.</div>}
      {chain.map((n) => {
        const sig = probeName(n.id);
        const on = sig === selectedSig;
        const ev = (evidence?.items || []).find((i) => i.file && `${i.file}:${i.line}` === n.src);
        return (
          <button key={n.id} type="button" onClick={() => onPick(sig, String(n.src || ""))}
                  className={`rounded-[8px] border px-3 py-2 text-left ${on ? "border-acc bg-acc-bg" : "border-sep bg-win hover:bg-fill"}`}>
            <span className="flex items-center gap-2">
              <span className="mono min-w-0 flex-1 truncate text-[12.5px] font-semibold">{String(n.short || n.label)}</span>
              {ev && <EvidenceBadge n={ev.n} selected={ev.n === selectedEv} />}
            </span>
            <span className="block text-[12px] text-t3">{String(n.kind || "")}{n.src ? ` · ${String(n.src).split("/").pop()}` : ""}</span>
          </button>
        );
      })}
      {chain.length > 0 && <p className="mt-2 text-[12.5px] leading-relaxed text-t3">Click a node to show its source and add it to the waveform.</p>}
    </aside>
  );
}

function TransitionTip({ tip, data, start, onClose, onDriver }:
  { tip: Transition & { driver?: { file: string; line: number | null } | null }; data: import("../../lib/api").Waveform; start: number; onClose: () => void; onDriver: () => void }) {
  const vals = expand(data, start, tip.cycle)[tip.cycle - start] || [];
  const other = data.short.map((s, i) => ({ s, i })).filter((o) => o.s !== tip.signal).slice(0, 1)
    .map((o) => `${o.s.split(".").pop()} = ${fmtValue(vals[o.i], (data.widths || [])[o.i] || 32)}`);
  return (
    <div role="dialog" aria-label="Transition" className="absolute z-20 w-[330px] rounded-[9px] bg-win p-3 text-[13px]"
         style={{ left: Math.min(tip.x + 8, 9999), top: tip.y + 4, boxShadow: "var(--fm-pop)" }}>
      <div className="mono text-[13px] font-semibold">{tip.signal.split(".").pop()}: {fmtValue(tip.from, tip.width)} → {fmtValue(tip.to, tip.width)}</div>
      <div className="mt-1 text-[12.5px] text-t2">cycle {tip.cycle}{other.length ? ` · ${other.join(" · ")}` : ""}</div>
      <div className="mt-2 flex items-center gap-2">
        {tip.driver === undefined ? <span className="text-[12.5px] text-t3">Finding the driver…</span>
          : tip.driver ? <button type="button" onClick={onDriver} className="text-[13px] text-acc hover:underline">Go to driver · line {tip.driver.line}</button>
          : <span className="text-[12.5px] text-t3">Driver not loaded (no design graph for this signal)</span>}
        {tip.driver && <Kbd>⌘J</Kbd>}
        <span className="flex-1" />
        <button type="button" onClick={onClose} aria-label="Close" className="text-t3 hover:text-t1">×</button>
      </div>
    </div>
  );
}

function HSplitter({ value, onDrag }: { value: number; onDrag: (dy: number) => void }) {
  const last = useRef<number | null>(null);
  return (
    <div role="separator" aria-orientation="horizontal" aria-label="Resize waveform" tabIndex={0} aria-valuenow={value} aria-valuemin={180} aria-valuemax={640}
         onKeyDown={(e) => { if (e.key === "ArrowUp") onDrag(-20); if (e.key === "ArrowDown") onDrag(20); }}
         onPointerDown={(e) => {
           last.current = e.clientY;
           const move = (ev: PointerEvent) => { if (last.current !== null) { onDrag(ev.clientY - last.current); last.current = ev.clientY; } };
           window.addEventListener("pointermove", move);
           window.addEventListener("pointerup", () => { last.current = null; window.removeEventListener("pointermove", move); }, { once: true });
         }}
         className="fm-handle-h shrink-0 cursor-row-resize" />
  );
}
