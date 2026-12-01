// Failure → Divergence → Source → Root cause → Repair → Verified. Each step selects its evidence.
import { ArrowRight, Check, X } from "lucide-react";
import type { InvestigationPath as Path } from "../../lib/api";
import type { OriginState } from "../../lib/origin";
import { EvidenceBadge } from "../../ui/kit";

type Step = { key: string; label: string; value: string; n: number | null; tone?: "ok" | "bad" };

export function verifiedText(v: NonNullable<Path["verified"]>): string {
  if (v.deterministic) return v.ok ? "1 run (no seed input)" : "failed";
  return v.n > 1 ? `${v.k} of ${v.n} seeds` : v.ok ? "1 run" : "failed";
}

export function divergenceText(path: Path, origin: OriginState): string {
  const d = path.divergence;
  if (!d) return "";
  if (origin.status === "found") return `cycle ${origin.cycle}`;
  if (origin.status === "loading") return "tracing…";
  return `${d.signal} at ${d.checked_at}`;
}

export function InvestigationPath({ path, origin, selected, onSelect, size = "md" }:
  { path: Path; origin: OriginState; selected: number | null; onSelect: (n: number) => void; size?: "md" | "sm" }) {
  const steps: Step[] = [];
  if (path.failure) steps.push({ key: "failure", label: "Failure", value: path.failure.label, n: path.failure.n });
  if (path.divergence) steps.push({ key: "divergence", label: "Divergence", value: divergenceText(path, origin), n: path.divergence.n });
  if (path.source) steps.push({ key: "source", label: "Source", value: `${path.source.file.split("/").pop()}${path.source.line ? `:${path.source.line}` : ""}`, n: path.source.n });
  if (path.root_cause?.label) steps.push({ key: "root", label: "Root cause", value: path.root_cause.label, n: path.root_cause.n });
  if (path.repair) steps.push({ key: "repair", label: "Repair", value: `+${path.repair.added} −${path.repair.removed}`, n: path.repair.n });
  if (path.verified) steps.push({ key: "verified", label: "Verified", value: verifiedText(path.verified), n: null, tone: path.verified.ok ? "ok" : "bad" });
  return (
    <nav aria-label="Investigation path" className="flex flex-wrap items-stretch gap-1">
      {steps.map((s, i) => {
        const on = s.n !== null && s.n === selected && s.key !== "root";
        const body = (
          <>
            <span className="flex items-center gap-1.5 text-[11px] text-t3">
              {s.n !== null ? <EvidenceBadge n={s.n} selected={on} />
                : s.tone === "ok" ? <Check size={13} strokeWidth={2.4} className="text-ok" aria-hidden="true" />
                : <X size={13} strokeWidth={2.4} className="text-bad" aria-hidden="true" />}
              {s.label}
            </span>
            <span className={`truncate font-medium text-t1 ${size === "sm" ? "text-[12.5px]" : "text-[13px]"}`}>{s.value}</span>
          </>
        );
        return (
          <div key={s.key} className="flex items-center gap-1">
            {s.n !== null ? (
              <button type="button" onClick={() => onSelect(s.n as number)} aria-pressed={on}
                      className={`flex min-w-0 max-w-[200px] flex-col gap-0.5 rounded-[7px] px-2.5 py-[7px] text-left ${
                        on ? "bg-win shadow-[0_0_0_1.5px_var(--fm-acc)]" : "hover:bg-fill"}`}>
                {body}
              </button>
            ) : (
              <div className={`flex min-w-0 flex-col gap-0.5 rounded-[7px] px-2.5 py-[7px]`}>{body}</div>
            )}
            {i < steps.length - 1 && <ArrowRight size={13} className="shrink-0 text-t3" aria-hidden="true" />}
          </div>
        );
      })}
    </nav>
  );
}
