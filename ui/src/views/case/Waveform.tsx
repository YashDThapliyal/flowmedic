// Waveform view (DESIGN_SPEC "Waveform"): signal column with value at cursor, group headers,
// a cycle ruler, one-bit traces, buses as hexagons with centered values, a red line and ruler
// triangle at the first wrong value with the region after it tinted, wrong bus values outlined red,
// evidence badges on transitions, and clickable transitions. Data comes from /waveform (Icarus).
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { api, type Waveform as WaveData } from "../../lib/api";

export type WaveBadge = { n: number; signal: string; cycle: number; selected: boolean };
export type Transition = { signal: string; cycle: number; from: string; to: string; x: number; y: number; width: number };

type Props = {
  data: WaveData; start: number; end: number;
  selected: string; cursor: number | null; firstWrong: number | null; wrongSignal?: string; wrongValue?: string;
  badges?: WaveBadge[]; compact?: boolean;
  onSelectSignal?: (signal: string) => void; onTransition?: (t: Transition) => void;
};

/** Parse a VCD value (hex digits, or x/z) to a bigint, or null for unknown values. */
export function toBig(v: string | undefined): bigint | null {
  if (!v || /[xzXZ]/.test(v)) return null;
  try { return BigInt(`0x${v}`); } catch { return null; }
}

/** Display a value at its width: binary up to 4 bits, else hex grouped by 4 digits ("0000_0000"). */
export function fmtValue(v: string | undefined, width: number): string {
  if (v === undefined) return "";
  if (/^[xzXZ]+$/.test(v)) return width > 1 ? "x".repeat(Math.min(4, Math.ceil(width / 4))) : "x";
  const b = toBig(v);
  if (b === null) return v;
  if (width <= 1) return b.toString();
  if (width <= 4) return b.toString(2).padStart(width, "0");
  const hex = b.toString(16).toUpperCase().padStart(Math.ceil(width / 4), "0");
  return hex.replace(/\B(?=(\w{4})+(?!\w))/g, "_");
}

/** The value of every column at each cycle in [start, end] (rows only list changes). */
export function expand(data: WaveData, start: number, end: number): string[][] {
  const cols = data.short.length;
  const out: string[][] = [];
  let cur: string[] = Array(cols).fill("x");
  let i = 0;
  for (let c = start; c <= end; c++) {
    while (i < data.rows.length && data.rows[i][0] <= c) { cur = data.rows[i][1]; i++; }
    out.push(cur);
  }
  return out;
}

function groupOf(name: string): string {
  const parts = name.split(".");
  return parts.length > 1 ? parts.slice(0, -1).filter((p) => !p.startsWith("genblk")).join(".") : "Top level";
}

const NAME_W = 230;
const RULER_H = 24;

export function Waveform({ data, start, end, selected, cursor, firstWrong, wrongSignal, wrongValue, badges = [], compact = false,
  onSelectSignal, onTransition }: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const [plotW, setPlotW] = useState(600);
  const [closed, setClosed] = useState<Set<string>>(new Set());
  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setPlotW(Math.max(200, el.clientWidth - (compact ? 240 : NAME_W) - 2)));
    ro.observe(el);
    return () => ro.disconnect();
  }, [compact]);

  const rowH = compact ? 34 : 38;
  const nameW = compact ? 240 : NAME_W;
  const n = end - start + 1;
  const px = plotW / n;
  const x = (c: number) => (c - start) * px;
  const values = useMemo(() => expand(data, start, end), [data, start, end]);
  const widths = data.widths || data.short.map(() => 32);
  const wrongBig = wrongValue !== undefined ? (() => { try { return BigInt(wrongValue); } catch { return null; } })() : null;
  const at = cursor ?? firstWrong;

  const groups = useMemo(() => {
    const out: { name: string; cols: number[] }[] = [];
    data.short.forEach((s, i) => {
      const g = groupOf(s);
      const hit = out.find((o) => o.name === g);
      if (hit) hit.cols.push(i); else out.push({ name: g, cols: [i] });
    });
    return out;
  }, [data.short]);
  const showGroups = groups.length > 1;

  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((k) => k * px >= 64) || 1000;
  const firstLabel = Math.ceil(start / step) * step;

  type Line = { kind: "group"; name: string } | { kind: "sig"; col: number };
  const lines: Line[] = [];
  for (const g of groups) {
    if (showGroups) lines.push({ kind: "group", name: g.name });
    if (!closed.has(g.name)) g.cols.forEach((col) => lines.push({ kind: "sig", col }));
  }
  const groupH = 24;
  let y = RULER_H;
  const placed = lines.map((l) => { const top = y; y += l.kind === "group" ? groupH : rowH; return { ...l, top }; });
  const totalH = y + 6;

  return (
    <div ref={wrap} className="w-full select-none overflow-hidden rounded-[8px] border border-sep bg-code" style={{ minWidth: 0 }}>
      <div className="flex">
        <div style={{ width: nameW }} className="shrink-0 border-r border-sep">
          <div className="flex items-center justify-between border-b border-sep px-3.5 text-[12px] text-t3" style={{ height: RULER_H }}>
            <span>Signal</span>{at !== null && <span className="num">at {at}</span>}
          </div>
          {placed.map((l) => l.kind === "group" ? (
            <button key={`g:${l.name}`} type="button" aria-expanded={!closed.has(l.name)}
                    onClick={() => setClosed((s) => { const nx = new Set(s); if (nx.has(l.name)) nx.delete(l.name); else nx.add(l.name); return nx; })}
                    className="flex w-full items-center gap-1 bg-panel px-3 text-left text-[12px] font-semibold text-t2" style={{ height: groupH }}>
              <ChevronDown size={12} className={closed.has(l.name) ? "-rotate-90" : ""} aria-hidden="true" />{l.name}
            </button>
          ) : (
            <button key={`s:${l.col}`} type="button" onClick={() => onSelectSignal?.(data.short[l.col])}
                    aria-pressed={data.short[l.col] === selected}
                    className={`flex w-full items-center justify-between gap-2 px-3.5 text-left ${data.short[l.col] === selected ? "bg-acc-bg" : ""}`}
                    style={{ height: rowH }}>
              <span className={`mono truncate text-[12.5px] ${data.short[l.col] === selected ? "font-bold text-t1" : "text-t1"}`} title={data.columns[l.col]}>
                {data.short[l.col].split(".").pop()}{widths[l.col] > 1 ? `[${widths[l.col] - 1}:0]` : ""}
              </span>
              {at !== null && at >= start && at <= end && (
                <span className={`mono shrink-0 text-[12px] num ${isWrong(l.col, values[at - start]?.[l.col]) ? "text-bad" : "text-t2"}`}>
                  {fmtValue(values[at - start]?.[l.col], widths[l.col])}
                </span>
              )}
            </button>
          ))}
        </div>
        <svg width={plotW} height={totalH} className="block shrink-0" role="img"
             aria-label={`Waveform, cycles ${start} to ${end}${firstWrong !== null ? `, first wrong value at ${firstWrong}` : ""}`}>
          {firstWrong !== null && firstWrong >= start && firstWrong <= end && (
            <rect x={x(firstWrong)} y={RULER_H} width={plotW - x(firstWrong)} height={totalH - RULER_H} fill="var(--fm-badBg)" opacity={0.7} />
          )}
          {placed.filter((l) => l.kind === "sig" && data.short[(l as { col: number }).col] === selected).map((l) => (
            <rect key="selrow" x={0} y={l.top} width={plotW} height={rowH} fill="var(--fm-accBg)" opacity={0.55} />
          ))}
          {Array.from({ length: n }, (_, i) => start + i).map((c) => (
            <line key={`t${c}`} x1={x(c)} x2={x(c)} y1={RULER_H - (c % step === 0 ? 7 : 3)} y2={RULER_H} stroke="var(--fm-sepS)" />
          ))}
          {Array.from({ length: Math.max(0, Math.floor((end - firstLabel) / step) + 1) }, (_, i) => firstLabel + i * step).map((c) => (
            <g key={`l${c}`}>
              <line x1={x(c)} x2={x(c)} y1={RULER_H} y2={totalH} stroke="var(--fm-grid)" />
              <text x={x(c) + 3} y={14} fontSize={11} fill="var(--fm-t3)" className="num">{c}</text>
            </g>
          ))}
          <line x1={0} x2={plotW} y1={RULER_H} y2={RULER_H} stroke="var(--fm-sep)" />
          {placed.map((l) => l.kind === "group" ? (
            <rect key={`gb:${l.name}`} x={0} y={l.top} width={plotW} height={groupH} fill="var(--fm-panel)" opacity={0.6} />
          ) : (
            <Trace key={`tr:${l.col}`} col={l.col} top={l.top} h={rowH} values={values} width={widths[l.col]} x={x} px={px} start={start}
                   selected={data.short[l.col] === selected} wrongFrom={data.short[l.col] === wrongSignal ? firstWrong : null}
                   wrongBig={wrongBig} onTransition={(c, from, to, tx, ty) => onTransition?.({ signal: data.short[l.col], cycle: c, from, to, x: tx + nameW, y: ty, width: widths[l.col] })} />
          ))}
          {cursor !== null && cursor !== firstWrong && cursor >= start && cursor <= end && (
            <line x1={x(cursor)} x2={x(cursor)} y1={RULER_H} y2={totalH} stroke="var(--fm-acc)" strokeWidth={1.5} />
          )}
          {firstWrong !== null && firstWrong >= start && firstWrong <= end && (
            <g>
              <line x1={x(firstWrong)} x2={x(firstWrong)} y1={RULER_H - 6} y2={totalH} stroke="var(--fm-bad)" strokeWidth={1.5} />
              <path d={`M${x(firstWrong) - 5},${RULER_H - 10} L${x(firstWrong) + 5},${RULER_H - 10} L${x(firstWrong)},${RULER_H - 2} Z`} fill="var(--fm-bad)" />
            </g>
          )}
          {badges.map((b) => {
            const line = placed.find((l) => l.kind === "sig" && data.short[(l as { col: number }).col] === b.signal);
            if (!line || b.cycle < start || b.cycle > end) return null;
            return (
              <g key={`b${b.n}`}>
                <circle cx={x(b.cycle) + 10} cy={line.top + 9} r={8} fill={b.selected ? "var(--fm-accStrong)" : "var(--fm-sigBg)"} />
                <text x={x(b.cycle) + 10} y={line.top + 12.5} fontSize={10} fontWeight={700} textAnchor="middle"
                      fill={b.selected ? "var(--fm-accFg)" : "var(--fm-sig)"}>{b.n}</text>
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );

  function isWrong(col: number, v: string | undefined): boolean {
    return data.short[col] === wrongSignal && wrongBig !== null && toBig(v) === wrongBig && firstWrong !== null && (at ?? 0) >= firstWrong;
  }
}

function Trace({ col, top, h, values, width, x, px, start, selected, wrongFrom, wrongBig, onTransition }: {
  col: number; top: number; h: number; values: string[][]; width: number; x: (c: number) => number; px: number; start: number;
  selected: boolean; wrongFrom: number | null; wrongBig: bigint | null;
  onTransition: (cycle: number, from: string, to: string, x: number, y: number) => void;
}) {
  const stroke = selected ? "var(--fm-sig)" : "var(--fm-trace)";
  const hi = top + 8;
  const lo = top + h - 8;
  const segs: { from: number; to: number; v: string }[] = [];
  values.forEach((row, i) => {
    const v = row[col];
    const last = segs[segs.length - 1];
    if (last && last.v === v) last.to = start + i;
    else segs.push({ from: start + i, to: start + i, v });
  });
  const hits = segs.slice(1).map((s, i) => ({ cycle: s.from, from: segs[i].v, to: s.v }));
  return (
    <g>
      {width <= 1 ? (
        <path fill="none" stroke={stroke} strokeWidth={selected ? 2 : 1.4} d={segs.map((s, i) => {
          const yv = /[xz]/i.test(s.v) ? (hi + lo) / 2 : s.v === "1" ? hi : lo;
          const x0 = x(s.from);
          const x1 = x(s.to + 1);
          return `${i === 0 ? "M" : "L"}${x0},${yv} L${x1},${yv}`;
        }).join(" ")} />
      ) : segs.map((s, i) => {
        const x0 = x(s.from);
        const x1 = x(s.to + 1);
        const k = Math.min(5, (x1 - x0) / 3);
        const mid = (hi + lo) / 2;
        const wrong = wrongFrom !== null && s.to >= wrongFrom && wrongBig !== null && toBig(s.v) === wrongBig;
        const unknown = /[xz]/i.test(s.v);
        const label = fmtValue(s.v, width);
        const fits = label.length * 7.4 + 8 < x1 - x0;
        return (
          <g key={i}>
            <path d={`M${x0},${mid} L${x0 + k},${hi} L${x1 - k},${hi} L${x1},${mid} L${x1 - k},${lo} L${x0 + k},${lo} Z`}
                  fill={wrong ? "var(--fm-badBg)" : unknown ? "var(--fm-fill2)" : "none"}
                  stroke={wrong ? "var(--fm-bad)" : stroke} strokeWidth={wrong || selected ? 1.6 : 1.1} />
            {fits && (
              <text x={(x0 + x1) / 2} y={mid + 4} fontSize={11.5} textAnchor="middle" fill={wrong ? "var(--fm-bad)" : "var(--fm-t1)"}
                    style={{ fontFamily: "var(--font-mono)" }}>{label}</text>
            )}
          </g>
        );
      })}
      {hits.map((t) => (
        <rect key={t.cycle} x={x(t.cycle) - Math.max(4, px / 3)} y={top} width={Math.max(8, (px / 3) * 2)} height={h} fill="transparent"
              className="cursor-pointer" onClick={() => onTransition(t.cycle, t.from, t.to, x(t.cycle), top + h)}>
          <title>{`cycle ${t.cycle}`}</title>
        </rect>
      ))}
    </g>
  );
}

/** Fetches a waveform window (cached per run, signals, window and revision). */
const waveCache = new Map<string, WaveData>();
export function useWave(runId: string, signals: string[], start: number, end: number, rev: "base" | "fix", enabled = true) {
  const key = `${runId}|${signals.join(",")}|${start}|${end}|${rev}`;
  const [state, setState] = useState<{ data: WaveData | null; status: "loading" | "ok" | "error"; error: string }>(
    () => ({ data: waveCache.get(key) || null, status: waveCache.has(key) ? "ok" : "loading", error: "" }));
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    if (!enabled || !signals.length) return;
    const hit = waveCache.get(key);
    if (hit) { setState({ data: hit, status: "ok", error: "" }); return; }
    let live = true;
    setState((s) => ({ data: s.data, status: "loading", error: "" }));
    api.waveform(runId, signals, Math.max(0, start), end, rev)
      .then((d) => { waveCache.set(key, d); if (live) setState({ data: d, status: "ok", error: "" }); })
      .catch((e: unknown) => { if (live) setState({ data: null, status: "error", error: e instanceof Error ? e.message : String(e) }); });
    return () => { live = false; };
  }, [key, enabled, nonce]); // eslint-disable-line react-hooks/exhaustive-deps
  return { ...state, retry: () => { waveCache.delete(key); setNonce((v) => v + 1); } };
}
