// The failure queue: cases grouped by failure signature (this replaces the old Bins page), with
// collapsible group headers and one Filter button. Used wide on Review and compact on case screens.
import { useMemo, useState, type ReactNode } from "react";
import { ChevronDown, ChevronRight, RotateCcw } from "lucide-react";
import type { QueueRow } from "../../lib/api";
import { statusOf } from "../../lib/status";
import { groupLabel } from "../../lib/titles";
import { Dot, Inline, Skeleton } from "../../ui/kit";

export type QueueFilter = { stage: string; tier: string; text: string };
export const NO_FILTER: QueueFilter = { stage: "", tier: "", text: "" };

export function applyFilter(rows: QueueRow[], f: QueueFilter): QueueRow[] {
  const q = f.text.trim().toLowerCase();
  return rows.filter((r) => (!f.stage || r.stage === f.stage) && (!f.tier || r.tier === f.tier)
    && (!q || `${r.case_id} ${r.title} ${r.design}`.toLowerCase().includes(q)));
}

/** Groups of two or more cases with the same signature keep their own header; the rest go in "Other". */
export function groupRows(rows: QueueRow[]): { key: string; label: string; rows: QueueRow[] }[] {
  const by = new Map<string, QueueRow[]>();
  for (const r of rows) by.set(r.bin || r.signature || "", [...(by.get(r.bin || r.signature || "") || []), r]);
  const groups: { key: string; label: string; rows: QueueRow[] }[] = [];
  const other: QueueRow[] = [];
  for (const [key, rs] of by) {
    if (rs.length >= 2) groups.push({ key, label: groupLabel(key), rows: rs });
    else other.push(...rs);
  }
  const rank = (rs: QueueRow[]) => (rs.some((r) => statusOf(r).needsYou) ? 0 : 1);
  groups.sort((a, b) => rank(a.rows) - rank(b.rows) || b.rows.length - a.rows.length);
  if (other.length) groups.push({ key: "__other", label: "Other", rows: other });
  return groups.map((g) => ({ ...g, rows: [...g.rows].sort(byAttention) }));
}

function byAttention(a: QueueRow, b: QueueRow): number {
  const order: Record<string, number> = { review: 0, input: 1, investigating: 2, approved: 3, rejected: 4, notrepro: 5, stopped: 6, waived: 7, recorded: 8 };
  return (order[statusOf(a).key] ?? 9) - (order[statusOf(b).key] ?? 9) || b.last_run - a.last_run;
}

type Props = {
  rows: QueueRow[] | null; selected: string; onSelect: (r: QueueRow) => void; onOpen: (r: QueueRow) => void;
  compact?: boolean; header?: ReactNode; footer?: ReactNode; empty?: ReactNode;
};

export function FailureQueue({ rows, selected, onSelect, onOpen, compact = false, header, footer, empty }: Props) {
  const groups = useMemo(() => groupRows(rows || []), [rows]);
  const flat = useMemo(() => groups.flatMap((g) => g.rows), [groups]);
  const [closed, setClosed] = useState<Set<string>>(new Set());
  const onKey = (e: React.KeyboardEvent) => {
    const i = flat.findIndex((r) => r.case_id === selected);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const next = flat[Math.min(flat.length - 1, Math.max(0, i + (e.key === "ArrowDown" ? 1 : -1)))];
      if (next) {
        onSelect(next);
        document.getElementById(`q-${next.case_id}`)?.scrollIntoView({ block: "nearest" });
      }
    } else if (e.key === "Enter" && i >= 0) {
      e.preventDefault();
      onOpen(flat[i]);
    }
  };
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {header}
      <div role="region" aria-label="Queue items" tabIndex={0} onKeyDown={onKey} className="min-h-0 flex-1 overflow-auto pb-3 outline-none">
        {rows === null && Array.from({ length: 6 }, (_, i) => (
          <div key={i} className="mx-2.5 mb-1 px-3 py-2.5"><Skeleton className="mb-2 h-3.5 w-4/5" /><Skeleton className="h-3 w-2/5" /></div>
        ))}
        {rows && rows.length === 0 && empty}
        {groups.map((g) => {
          const isClosed = closed.has(g.key);
          return (
            <div key={g.key}>
              <button type="button" aria-expanded={!isClosed}
                      onClick={() => setClosed((s) => { const n = new Set(s); if (n.has(g.key)) n.delete(g.key); else n.add(g.key); return n; })}
                      className={`flex w-full items-center gap-1.5 pb-1 pt-3 text-left text-[11px] text-t3 hover:text-t2 ${compact ? "px-4" : "px-[22px]"}`}>
                {isClosed ? <ChevronRight size={12} aria-hidden="true" /> : <ChevronDown size={12} aria-hidden="true" />}
                <span className="truncate font-semibold" title={g.key}>{g.label}</span>
                <span className="num">{g.rows.length}</span>
              </button>
              {!isClosed && (
                <div role="listbox" aria-label={g.label}>
                  {g.rows.map((r) => (
                    <QueueItem key={r.case_id} row={r} selected={r.case_id === selected} compact={compact}
                               onClick={() => onSelect(r)} onDoubleClick={() => onOpen(r)} />
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
      {footer}
    </div>
  );
}

function QueueItem({ row, selected, compact, onClick, onDoubleClick }:
  { row: QueueRow; selected: boolean; compact: boolean; onClick: () => void; onDoubleClick: () => void }) {
  const s = statusOf(row);
  return (
    <div id={`q-${row.case_id}`} role="option" aria-selected={selected} onClick={onClick} onDoubleClick={onDoubleClick}
         className={`mb-0.5 cursor-default rounded-[8px] px-3 py-2.5 ${compact ? "mx-2" : "mx-2.5"} ${selected ? "bg-sel" : "hover:bg-fill"}`}>
      <div className="flex items-start gap-2">
        <span className="mt-[6px]"><Dot tone={s.tone} /></span>
        <span className={`line-clamp-2 flex-1 text-[13.5px] leading-[1.3] text-t1 ${s.needsYou ? "font-semibold" : "font-medium"}`}>
          <Inline text={row.title || row.case_id} />
        </span>
      </div>
      <div className="ml-[15px] mt-1 flex items-center gap-2 text-[12px] text-t3">
        <span className="text-t2">{s.label}</span>
        {row.tag === "REGRESSED" && s.key !== "approved" && (
          <span className="inline-flex items-center gap-0.5 text-[11px] font-medium text-bad">
            <RotateCcw size={11} strokeWidth={2} aria-hidden="true" />Regressed
          </span>
        )}
        <span className="flex-1" />
        <span className={`mono shrink-0 text-[11px] ${selected ? "text-t2" : ""}`}>{row.case_id}</span>
      </div>
    </div>
  );
}
