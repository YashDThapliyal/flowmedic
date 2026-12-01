// Pip: a small chip with one constant gentle face. Only pins, eyes, a scan line, thinking dots,
// a blue "needs you" marker, an orange flag and pin colors change. The SVG is decorative
// (aria-hidden); the status text beside it is what screen readers hear.
import type { PipMode } from "../lib/pip";

const PINS: { x: number; y: number; w: number; h: number }[] = [
  ...[20.5, 27.5, 34.5, 41.5].map((x) => ({ x, y: 8, w: 3, h: 6 })),
  ...[20.5, 27.5, 34.5, 41.5].map((y) => ({ x: 50, y, w: 6, h: 3 })),
  ...[41.5, 34.5, 27.5, 20.5].map((x) => ({ x, y: 50, w: 3, h: 6 })),
  ...[41.5, 34.5, 27.5, 20.5].map((y) => ({ x: 8, y, w: 6, h: 3 })),
];

export function Pip({ mode, size = 28, animate = true }: { mode: PipMode; size?: number; animate?: boolean }) {
  const run = animate && mode === "running";
  const eyes = mode === "reading" ? { x1: 25.5, x2: 35.5, y: 31.5 } : mode === "thinking" ? { x1: 27, x2: 37, y: 28.5 } : { x1: 27, x2: 37, y: 30 };
  const pinFill = (i: number) =>
    mode === "pass" ? "var(--ok)" : mode === "fail" && i === 5 ? "var(--err)" : "var(--pip-pin)";
  return (
    <svg className={`pip shrink-0${animate ? "" : " paused"}`} width={size} height={size} viewBox="-4 -8 72 72" aria-hidden="true"
         data-pip-mode={mode}>
      <g className={mode === "fail" && animate ? "shake-once" : undefined}>
        {PINS.map((p, i) => (
          <rect key={i} x={p.x} y={p.y} width={p.w} height={p.h} rx="1" fill={pinFill(i)}
                className={run ? "pin-run" : undefined} style={run ? { animationDelay: `${(i * 0.1).toFixed(1)}s` } : undefined} />
        ))}
        <rect x="14" y="14" width="36" height="36" rx="7" fill="var(--pip-body)" />
        <rect x="19" y="19" width="26" height="26" rx="4" fill="var(--pip-die)" />
        {mode === "probing" && (
          <rect x="19" y="21" width="26" height="1.5" fill="var(--pip-accent)" opacity="0.75" className={animate ? "beam-on" : undefined} />
        )}
        <circle cx="20" cy="20" r="1.2" fill="var(--pip-pin)" />
        <circle cx={eyes.x1} cy={eyes.y} r="2.5" fill="var(--pip-face)" className={animate && mode === "idle" ? "eye-blink" : undefined} />
        <circle cx={eyes.x2} cy={eyes.y} r="2.5" fill="var(--pip-face)" className={animate && mode === "idle" ? "eye-blink" : undefined} />
        <path d="M27 37 Q32 40 37 37" fill="none" stroke="var(--pip-face)" strokeWidth="2" strokeLinecap="round" />
      </g>
      {mode === "thinking" &&
        [26, 32, 38].map((cx, i) => (
          <circle key={cx} cx={cx} cy="2" r="1.6" fill="var(--label-2)" className={animate ? "tdot" : undefined}
                  style={{ animationDelay: `${i * 0.2}s` }} />
        ))}
      {mode === "escalated" && (
        <>
          <rect x="46.5" y="-6" width="1.5" height="14" fill="var(--warn)" />
          <path d="M48 -6 L56 -3 L48 0 Z" fill="#FF9F0A" />
        </>
      )}
      {mode === "needs_you" && (
        <>
          <circle cx="53" cy="11" r="4.5" fill="var(--pip-accent)" />
          <circle cx="53" cy="11" r="1.6" fill="#FFFFFF" />
        </>
      )}
    </svg>
  );
}

/** Focus mode: a plain status dot instead of the avatar. */
export function StatusDot({ mode }: { mode: PipMode }) {
  const color = mode === "pass" ? "var(--ok)" : mode === "fail" ? "var(--err)" : mode === "escalated" ? "var(--warn)"
    : mode === "needs_you" ? "var(--accent)" : "var(--label-3)";
  return <span aria-hidden="true" className="inline-block size-2.5 rounded-full" style={{ background: color }} />;
}
