// Waveform strip: only the probed signals (and the failing signal), over the agent's cycle window
// plus padding. Windows load lazily from the server (never a whole dump). Buses show hex values;
// X/Z are highlighted; the cursor marks the divergence cycle with expected vs observed.
import { useEffect, useMemo, useState } from "react";
import { api, type Waveform as Wave } from "../lib/api";
import { ErrorState, Skeleton } from "./ui";

const LANE = 44;
const NAME_W = 168;

/** Test values are decimal, waveform values hex: show both as hex. */
export function hex(v?: string): string {
  if (v === undefined || v === "") return "";
  try { return `0x${BigInt(/^[0-9]+$/.test(v) ? v : `0x${v}`).toString(16)}`; } catch { return v; }
}
const leftTrim = (n: string, max = 22) => (n.length > max ? `…${n.slice(-(max - 1))}` : n);

type Props = {
  runId: string;
  signals: string[];
  start: number;
  end: number;
  cursor?: { cycle: number; signal?: string; expected?: string; observed?: string };
  onJump: (signal: string) => void;
};

export function Waveform({ runId, signals, start, end, cursor, onJump }: Props) {
  const [wave, setWave] = useState<Wave | null>(null);
  const [error, setError] = useState("");
  const [width, setWidth] = useState(800);
  const key = `${signals.join(",")}:${start}:${end}`;
  useEffect(() => {
    setWave(null); setError("");
    const t0 = performance.now();
    api.waveform(runId, signals, start, end)
      .then((w) => { setWave(w); (window as unknown as { __waveMs?: number }).__waveMs = performance.now() - t0; })
      .catch((e) => setError(String(e.message || e)));
  }, [runId, key]); // eslint-disable-line react-hooks/exhaustive-deps

  const lanes = useMemo(() => {
    if (!wave) return [];
    return wave.columns.map((_, ci) => {
      const segs: { from: number; to: number; value: string }[] = [];
      wave.rows.forEach(([cyc, vals], ri) => {
        const to = ri + 1 < wave.rows.length ? wave.rows[ri + 1][0] : wave.end + 1;
        const prev = segs[segs.length - 1];
        if (prev && prev.value === vals[ci]) prev.to = to;
        else segs.push({ from: cyc, to, value: vals[ci] });
      });
      return segs;
    });
  }, [wave]);

  if (error) return <ErrorState title="The waveform could not load" body={`${error}. Waveforms are re-simulated locally and need Docker.`} />;
  if (!wave) return <div className="flex flex-col gap-3 p-6">{signals.map((s) => <Skeleton key={s} className="h-9" />)}</div>;

  const span = Math.max(1, wave.end + 1 - wave.start);
  const x = (cyc: number) => ((cyc - wave.start) / span) * width;
  const ticks = Array.from({ length: 5 }, (_, i) => Math.round(wave.start + (i * (span - 1)) / 4));
  const isX = (v: string) => /[xz]/i.test(v);
  const ci0 = cursor?.signal ? wave.short.findIndex((n) => n.endsWith(cursor.signal!)) : -1;
  const resim = ci0 >= 0 && cursor ? lanes[ci0].find((sg) => cursor.cycle >= sg.from && cursor.cycle < sg.to)?.value : undefined;
  return (
    <div className="flex flex-col gap-3">
      <div className="relative overflow-hidden rounded-[10px] border border-sep" ref={(el) => { if (el) setWidth(Math.max(200, el.clientWidth - NAME_W - 24)); }}>
        <div className="grid border-b border-sep bg-bg-3" style={{ gridTemplateColumns: `${NAME_W}px 1fr` }}>
          <span className="t-caption px-3 py-2 text-label-2">Signal</span>
          <div className="t-caption tnum relative flex justify-between px-3 py-2 text-label-2">
            {ticks.map((t) => <span key={t}>{t}</span>)}
          </div>
        </div>
        {wave.short.map((name, ci) => (
          <div key={name} className="grid border-b border-sep last:border-b-0" style={{ gridTemplateColumns: `${NAME_W}px 1fr`, height: LANE }}>
            <button type="button" onClick={() => onJump(name)} title={`Open the line that drives ${name}`}
                    className="mono truncate px-3 text-left text-[12px] font-medium text-label hover:text-accent">{leftTrim(name)}</button>
            <svg className="mx-3 my-auto block cursor-pointer" width={width} height={28} role="img" onClick={() => onJump(name)}
                 aria-label={`${name}: ${lanes[ci].map((s) => `${s.value} from cycle ${s.from}`).join(", ")}`}>
              {lanes[ci].map((s, i) => {
                const x0 = x(s.from), x1 = x(s.to);
                const oneBit = (wave.widths?.[ci] ?? 2) === 1 && /^[01]$/.test(s.value);
                if (oneBit) {
                  const y = s.value === "1" ? 4 : 24;
                  const nextVal = lanes[ci][i + 1]?.value;
                  const ny = nextVal === "1" ? 4 : nextVal === "0" ? 24 : y;
                  return <path key={i} d={`M${x0} ${y} L${x1} ${y}${nextVal !== undefined ? ` L${x1} ${ny}` : ""}`}
                               fill="none" stroke="var(--label)" strokeWidth={1.5} />;
                }
                // red only where the re-simulated value at the cursor really differs from the expected one
                const bad = cursor && name.endsWith(cursor.signal || "\u0000") && cursor.cycle >= s.from && cursor.cycle < s.to
                  && hex(s.value) !== hex(cursor.expected);
                return (
                  <g key={i}>
                    <rect x={x0 + 0.5} y={2} width={Math.max(1, x1 - x0 - 2)} height={24} rx={4}
                          fill={isX(s.value) || bad ? "var(--err-tint)" : "var(--bg)"}
                          stroke={isX(s.value) || bad ? "var(--err)" : "var(--label-3)"} strokeWidth={isX(s.value) || bad ? 1.5 : 1} />
                    {x1 - x0 > 8 * Math.min(10, s.value.length) + 8 && (
                      <text x={(x0 + x1) / 2} y={18} textAnchor="middle" className="mono" fontSize={11}
                            fill={isX(s.value) || bad ? "var(--err)" : "var(--label)"}>
                        {isX(s.value) ? s.value.toUpperCase() : `0x${s.value}`}
                      </text>
                    )}
                  </g>
                );
              })}
            </svg>
          </div>
        ))}
        {cursor && cursor.cycle >= wave.start && cursor.cycle <= wave.end && (
          <>
            <div aria-hidden="true" className="pointer-events-none absolute bottom-0 top-[33px] border-l-[1.5px] border-accent"
                 style={{ left: NAME_W + 12 + x(cursor.cycle) }} />
            <span className="t-caption tnum mono pointer-events-none absolute top-[7px] -translate-x-1/2 rounded-[4px] bg-accent px-1.5 py-px text-white"
                  style={{ left: NAME_W + 12 + x(cursor.cycle) }}>{cursor.cycle}</span>
          </>
        )}
      </div>
      {cursor && (
        <p className="t-readable">
          At cycle <span className="mono tnum">{cursor.cycle}</span>
          {cursor.signal ? <>: <span className="mono">{cursor.signal}</span> expected <strong className="mono">{hex(cursor.expected)}</strong>, observed{" "}
            <strong className="mono text-err">{hex(cursor.observed)}</strong> (the failing test's check).</> : "."}
        </p>
      )}
      {cursor?.signal && resim !== undefined && hex(resim) !== hex(cursor.observed) && (
        <p className="t-caption max-w-2xl text-label-2">
          The bus itself reads <span className="mono">{hex(resim)}</span> at that cycle in the re-simulation: the testbench compares a value
          it captured earlier in the transaction, so the strip shows where to look, not the compared value.
        </p>
      )}
      <p className="t-caption text-label-2">{wave.simulator} · {wave.design} · cycles {wave.start}–{wave.end} · sampled where the testbench checks</p>
      {wave.vcd && (
        <div className="flex items-center gap-2">
          <code className="mono t-caption min-w-0 truncate text-label-2" title="Open this window in the Surfer waveform viewer">
            surfer {wave.vcd}{cursor ? `   # go to t = ${cursor.cycle * wave.period} ns (cycle ${cursor.cycle})` : ""}
          </code>
          <button type="button" className="t-caption shrink-0 text-label-2 hover:text-label hover:underline"
                  onClick={() => navigator.clipboard?.writeText(`surfer ${wave.vcd}${cursor ? `  # go to t = ${cursor.cycle * wave.period} ns` : ""}`)}>Copy Surfer command</button>
        </div>
      )}
    </div>
  );
}
