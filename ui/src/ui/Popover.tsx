// A small anchored popover (click outside or Escape closes it).
import { useEffect, useRef, useState, type ReactNode } from "react";

export function Popover({ trigger, children, align = "end", width = 280 }:
  { trigger: (open: boolean, toggle: () => void) => ReactNode; children: (close: () => void) => ReactNode; align?: "start" | "end"; width?: number }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("mousedown", onDown); window.removeEventListener("keydown", onKey); };
  }, [open]);
  return (
    <div ref={ref} className="relative">
      {trigger(open, () => setOpen((o) => !o))}
      {open && (
        <div role="dialog" className={`absolute top-full z-40 mt-1.5 rounded-[9px] bg-win p-3 ${align === "end" ? "right-0" : "left-0"}`}
             style={{ width, boxShadow: "var(--fm-pop)" }}>
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}
