// Shared V3 building blocks. Colors come only from the tokens in styles.css.
import type { ButtonHTMLAttributes, ReactNode } from "react";

type Variant = "primary" | "secondary" | "plain";

export function Button({ variant = "secondary", size = "md", className = "", ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" | "lg" }) {
  const sizes = { sm: "h-6 px-2.5 text-[12px]", md: "h-7 px-3 text-[13px]", lg: "h-9 px-4 text-[14px]" };
  const variants: Record<Variant, string> = {
    primary: "bg-acc-strong text-acc-fg font-semibold hover:brightness-110 disabled:bg-fill2 disabled:text-t3 disabled:hover:brightness-100",
    secondary: "bg-btn text-t1 font-medium border border-btn-b hover:bg-fill disabled:text-t3 disabled:hover:bg-btn",
    plain: "text-t1 hover:bg-fill disabled:text-t3",
  };
  return <button type="button" {...rest}
    className={`inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-[6px] ${sizes[size]} ${variants[variant]} ${className}`} />;
}

export function IconButton({ label, pressed, className = "", children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { label: string; pressed?: boolean }) {
  return (
    <button type="button" aria-label={label} title={label} aria-pressed={pressed} {...rest}
            className={`inline-flex size-7 shrink-0 items-center justify-center rounded-[6px] text-t2 hover:bg-fill ${pressed ? "bg-fill2 text-t1" : ""} ${className}`}>
      {children}
    </button>
  );
}

export function Segmented<T extends string>({ value, options, onChange, label, size = "md" }:
  { value: T; options: { value: T; label: ReactNode }[]; onChange: (v: T) => void; label: string; size?: "sm" | "md" }) {
  return (
    <div role="tablist" aria-label={label} className="inline-flex shrink-0 rounded-[7px] bg-fill p-[2px]">
      {options.map((o) => (
        <button key={o.value} type="button" role="tab" aria-selected={o.value === value} onClick={() => onChange(o.value)}
                className={`rounded-[5px] px-3 ${size === "sm" ? "h-6 text-[12px]" : "h-[26px] text-[13px]"} ${
                  o.value === value ? "bg-win font-medium text-t1 shadow-[0_0_0_0.5px_var(--fm-sepS),0_1px_2px_rgba(0,0,0,0.08)]" : "text-t2 hover:text-t1"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export type Tone = "acc" | "ok" | "warn" | "bad" | "muted" | "sig";
const DOT: Record<Tone, string> = { acc: "bg-acc", ok: "bg-ok", warn: "bg-warn", bad: "bg-bad", muted: "bg-t3", sig: "bg-sig" };
const TEXT: Record<Tone, string> = { acc: "text-acc", ok: "text-ok", warn: "text-warn", bad: "text-bad", muted: "text-t3", sig: "text-sig" };

export function Dot({ tone, size = 7 }: { tone: Tone; size?: number }) {
  return <span aria-hidden="true" className={`inline-block shrink-0 rounded-full ${DOT[tone]}`} style={{ width: size, height: size }} />;
}
export const toneText = (t: Tone): string => TEXT[t];

/** The numbered evidence circle. Same number = same evidence in every view. */
export function EvidenceBadge({ n, selected = false, size = 15, onClick }:
  { n: number; selected?: boolean; size?: number; onClick?: () => void }) {
  const cls = `inline-flex shrink-0 items-center justify-center rounded-full font-bold leading-none num ${
    selected ? "bg-acc-strong text-acc-fg" : "bg-sig-bg text-sig"}`;
  const style = { width: size, height: size, fontSize: Math.max(9, Math.round(size * 0.6)) };
  if (onClick) {
    return <button type="button" aria-label={`Evidence ${n}`} aria-pressed={selected} onClick={onClick} className={cls} style={style}>{n}</button>;
  }
  return <span aria-label={`Evidence ${n}`} className={cls} style={style}>{n}</span>;
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="inline-flex h-[18px] items-center rounded-[4px] border border-sep px-1 font-sans text-[11px] text-t2">{children}</kbd>;
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div aria-hidden="true" className={`skeleton ${className}`} />;
}

export function SectionLabel({ children }: { children: ReactNode }) {
  return <div className="t-label mb-2">{children}</div>;
}

/** What a screen shows when the API cannot supply a value: never an invented number. */
export function NotLoaded({ children = "Not loaded" }: { children?: ReactNode }) {
  return <span className="text-[12px] text-t3">{children}</span>;
}

export function Empty({ title, body, action }: { title: string; body?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2 px-6 py-10">
      <div className="t-section">{title}</div>
      {body && <div className="max-w-[440px] text-[13px] leading-relaxed text-t2">{body}</div>}
      {action}
    </div>
  );
}

/** "Start Docker to trace …" and other views that need a tool that is not running. */
export function Unavailable({ title, body, onRetry }: { title: string; body: ReactNode; onRetry?: () => void }) {
  return (
    <div role="status" className="rounded-[8px] bg-fill px-3.5 py-3 text-[13px] leading-relaxed text-t2">
      <b className="font-semibold text-t1">{title}</b> {body}
      {onRetry && <> <button type="button" onClick={onRetry} className="font-medium text-t1 underline">Retry</button></>}
    </div>
  );
}

/** Agent text with `code` spans rendered in the mono face (backticks are never shown). */
export function Inline({ text, className = "" }: { text: string; className?: string }) {
  const parts = (text || "").split(/`([^`]+)`/);
  return <>{parts.map((p, i) => (i % 2 ? <code key={i} className={`mono text-[0.92em] ${className}`}>{p}</code> : <span key={i}>{p}</span>))}</>;
}
