// Shared primitives: one button set, one tag style, status glyphs (icon + label, never color
// alone), skeletons, and the empty state (the only place Pip appears outside the case header).
import type { ButtonHTMLAttributes, ReactNode, SelectHTMLAttributes } from "react";
import { AlertTriangle, ChevronDown, CheckCircle2, Circle, CircleDot, Flag, Hand, MinusCircle, XCircle } from "lucide-react";
import { Pip } from "./Pip";

type Variant = "primary" | "secondary" | "ghost";

export function Button({ variant = "secondary", size = "md", className = "", ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "md" | "lg" }) {
  const base = "inline-flex items-center justify-center gap-1.5 rounded-[6px] font-[inherit] transition-colors duration-150 " +
    "disabled:cursor-not-allowed whitespace-nowrap select-none";
  const h = size === "lg" ? "h-8 px-3.5" : "h-7 px-2.5";
  const v = variant === "primary"
    ? "bg-accent text-white font-semibold hover:brightness-110 disabled:bg-fill disabled:text-label-3 disabled:hover:brightness-100"
    : variant === "secondary"
      ? "border border-sep bg-bg text-label hover:bg-bg-2 disabled:opacity-50"
      : "text-label-2 hover:bg-bg-2 hover:text-label disabled:opacity-50";
  return <button type="button" className={`${base} ${h} ${v} ${className}`} {...rest} />;
}

export function Tag({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "accent" | "warn" | "err" | "ok" }) {
  const t = { neutral: "text-label-2 border-sep", accent: "text-accent border-accent/40", warn: "text-warn border-warn/40",
              err: "text-err border-err/40", ok: "text-ok border-ok/40" }[tone];
  return <span className={`t-caption inline-flex items-center gap-1 rounded-[6px] border px-1.5 py-0.5 ${t}`}>{children}</span>;
}

const OUTCOME: Record<string, { icon: typeof Circle; label: string; tone: string }> = {
  fixed: { icon: CheckCircle2, label: "Fixed", tone: "text-ok" },
  escalated: { icon: Flag, label: "Escalated", tone: "text-warn" },
  not_fixed: { icon: XCircle, label: "Not fixed", tone: "text-err" },
  invalid_patch: { icon: XCircle, label: "Patch failed", tone: "text-err" },
  error: { icon: AlertTriangle, label: "Error", tone: "text-err" },
  budget_exceeded: { icon: AlertTriangle, label: "Budget hit", tone: "text-err" },
  rejected: { icon: MinusCircle, label: "Rejected", tone: "text-label-2" },
  stopped: { icon: MinusCircle, label: "Stopped", tone: "text-label-2" },
  unverified: { icon: Circle, label: "Unverified", tone: "text-label-2" },
  no_failure: { icon: Circle, label: "No failure", tone: "text-label-2" },
  running: { icon: CircleDot, label: "Running", tone: "text-accent" },
  needs_you: { icon: Hand, label: "Needs you", tone: "text-accent" },
};

export function OutcomeGlyph({ outcome, withLabel = true, size = 16 }: { outcome: string; withLabel?: boolean; size?: number }) {
  const o = OUTCOME[outcome] || { icon: Circle, label: outcome || "–", tone: "text-label-2" };
  const Icon = o.icon;
  return (
    <span className={`inline-flex items-center gap-1.5 ${o.tone}`}>
      <Icon size={size} strokeWidth={1.75} aria-hidden="true" />
      {withLabel ? <span className="text-label">{o.label}</span> : <span className="sr-only">{o.label}</span>}
    </span>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} aria-hidden="true" />;
}

export function EmptyState({ title, body, action, pip = true }: { title: string; body?: string; action?: ReactNode; pip?: boolean }) {
  return (
    <div className="flex h-full min-h-60 flex-col items-center justify-center gap-3 px-6 text-center">
      {pip && <Pip mode="idle" size={56} animate={false} />}
      <p className="t-headline">{title}</p>
      {body && <p className="max-w-sm text-label-2">{body}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ title, body }: { title: string; body: string }) {
  return (
    <div role="alert" className="flex h-full min-h-60 flex-col items-center justify-center gap-2 px-6 text-center">
      <AlertTriangle size={20} className="text-err" aria-hidden="true" />
      <p className="t-headline">{title}</p>
      <p className="max-w-md text-label-2">{body}</p>
    </div>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="t-caption mono rounded border border-sep px-1 text-label-2">{children}</kbd>;
}

/** Agent text: `code` as a mono span and **bold** without the asterisks (no raw markdown on screen). */
export function Inline({ text }: { text: string }) {
  const parts = text.replace(/\*\*/g, "").split(/(`[^`]+`)/g);
  return <>{parts.map((p, i) => p.startsWith("`") && p.endsWith("`") && p.length > 2
    ? <code key={i} className="mono text-[0.92em]">{p.slice(1, -1)}</code> : <span key={i}>{p}</span>)}</>;
}

/** Split agent prose into a headline (first clause, whole) and the rest. */
export function headline(text: string): [string, string] {
  const first = text.split(/(?<=\.)\s/)[0].replace(/\.$/, "");
  const restOf = text.slice(text.indexOf(first) + first.length).replace(/^\.\s*/, "");
  if (first.length <= 110) return [first, restOf];
  const cut = first.slice(40).search(/[:;]\s|,\s/);
  if (cut < 0) return [first, restOf];
  const at = 40 + cut;
  const head = first.slice(0, at);
  const tail = first.slice(at + 1).trim();
  return [head, `${tail.charAt(0).toUpperCase()}${tail.slice(1)}. ${restOf}`.trim()];
}

/** The one select style: a 28px control matching the secondary button, with the app's chevron. */
export function Select({ className = "", children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <span className={`relative inline-flex ${className}`}>
      <select {...rest} className="h-7 appearance-none rounded-[6px] border border-sep bg-bg pl-2.5 pr-7 text-label hover:bg-bg-2 focus:border-accent focus:outline-none">
        {children}
      </select>
      <ChevronDown size={14} aria-hidden="true" className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-label-2" />
    </span>
  );
}
