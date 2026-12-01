// A side panel with a pixel width the user can drag (with a small grab handle). Widths persist.
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

type Props = {
  id: string; side: "left" | "right"; width: number; min: number; max: number;
  className?: string; label: string; children: ReactNode; as?: "nav" | "section" | "aside";
};

function stored(id: string, fallback: number): number {
  try {
    const v = Number(localStorage.getItem(`fm.w.${id}`));
    return Number.isFinite(v) && v > 0 ? v : fallback;
  } catch {
    return fallback;
  }
}

export function Pane({ id, side, width, min, max, className = "", label, children, as = "section" }: Props) {
  const [w, setW] = useState(() => Math.min(max, Math.max(min, stored(id, width))));
  const drag = useRef<{ x: number; w: number } | null>(null);
  useEffect(() => { try { localStorage.setItem(`fm.w.${id}`, String(w)); } catch { /* ignore */ } }, [id, w]);

  const onMove = useCallback((e: PointerEvent) => {
    if (!drag.current) return;
    const dx = e.clientX - drag.current.x;
    setW(Math.min(max, Math.max(min, drag.current.w + (side === "left" ? dx : -dx))));
  }, [max, min, side]);
  const onUp = useCallback(() => {
    drag.current = null;
    window.removeEventListener("pointermove", onMove);
    document.body.style.cursor = "";
  }, [onMove]);
  const start = (e: React.PointerEvent) => {
    drag.current = { x: e.clientX, w };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp, { once: true });
    document.body.style.cursor = "col-resize";
  };
  const onKey = (e: React.KeyboardEvent) => {
    const step = e.shiftKey ? 40 : 10;
    const grow = side === "left" ? "ArrowRight" : "ArrowLeft";
    const shrink = side === "left" ? "ArrowLeft" : "ArrowRight";
    if (e.key === grow) setW((v) => Math.min(max, v + step));
    if (e.key === shrink) setW((v) => Math.max(min, v - step));
  };
  const Tag = as;
  const handle = (
    <div role="separator" aria-orientation="vertical" aria-label={`Resize ${label}`} aria-valuenow={w} aria-valuemin={min}
         aria-valuemax={max} tabIndex={0} onPointerDown={start} onKeyDown={onKey}
         className="fm-handle shrink-0 cursor-col-resize" style={{ width: 1 }} />
  );
  return (
    <>
      {side === "right" && handle}
      <Tag aria-label={label} className={`flex min-h-0 shrink-0 flex-col ${className}`} style={{ width: w }}>{children}</Tag>
      {side === "left" && handle}
    </>
  );
}
