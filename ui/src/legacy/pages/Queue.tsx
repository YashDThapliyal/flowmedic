// Queue (home): what needs a look, newest regressions first. Keyboard: j/k move, Enter opens,
// x selects, / filters. Virtualized so hundreds of cases scroll smoothly.
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useVirtualizer } from "@tanstack/react-virtual";
import { api, sigLabel, age, type QueueRow } from "../lib/api";
import { EmptyState, ErrorState, Kbd, OutcomeGlyph, Skeleton, Tag } from "../components/ui";
import { TriageBar } from "../components/TriageBar";

// The Agent column carries the outcome glyph + label; Owner shows only when someone owns a case.
const cols = (owner: boolean) => `28px minmax(180px,1.6fr) 110px 64px 104px minmax(160px,1.6fr) 112px 84px ${owner ? "64px " : ""}92px 56px`;
const LAST_NIGHT_S = 24 * 3600;

export function Queue() {
  const [rows, setRows] = useState<QueueRow[] | null>(null);
  const [error, setError] = useState("");
  const [params, setParams] = useSearchParams();
  const filter = params.get("q") || "";
  const scope = params.get("scope") || "recent";
  const [cursor, setCursor] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const navigate = useNavigate();
  const filterRef = useRef<HTMLInputElement>(null);
  const scroller = useRef<HTMLDivElement>(null);

  const reload = () => api.queue().then((d) => setRows(d.rows)).catch((e) => setError(String(e.message || e)));
  useEffect(() => { reload(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const shown = useMemo(() => {
    let r = rows || [];
    if (scope === "recent") {
      // "since last night" = the latest overnight batch: within 24 h of the newest case, not of
      // the wall clock, so recorded runs still show the morning view days later
      const newest = Math.max(0, ...r.map((x) => x.first_seen));
      r = r.filter((x) => x.first_seen >= newest - LAST_NIGHT_S);
    }
    if (filter) {
      const f = filter.toLowerCase();
      r = r.filter((x) => `${x.case_id} ${x.design} ${x.tier} ${x.stage} ${x.tag} ${x.outcome} ${x.signature}`.toLowerCase().includes(f));
    }
    return r;
  }, [rows, filter, scope]);
  const hasOwner = (rows || []).some((x) => x.owner);

  const v = useVirtualizer({ count: shown.length, getScrollElement: () => scroller.current, estimateSize: () => 36, overscan: 12 });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.closest("input, textarea, select, [contenteditable]");
      if (typing) {
        if (e.key === "Escape") (e.target as HTMLElement).blur();
        return;
      }
      if (e.key === "/") { e.preventDefault(); filterRef.current?.focus(); }
      else if (e.key === "j") { setCursor((c) => Math.min(shown.length - 1, c + 1)); }
      else if (e.key === "k") { setCursor((c) => Math.max(0, c - 1)); }
      else if (e.key === "Enter" && shown[cursor]) { navigate(`/run/${shown[cursor].run_id}`); }
      else if (e.key === "x" && shown[cursor]) {
        const id = shown[cursor].case_id;
        setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shown, cursor, navigate]);
  useEffect(() => { v.scrollToIndex(cursor, { align: "auto" }); }, [cursor, v]);

  const counts = useMemo(() => ({
    NEW: shown.filter((r) => r.tag === "NEW").length, REGRESSED: shown.filter((r) => r.tag === "REGRESSED").length,
  }), [shown]);

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-end gap-x-6 gap-y-3 px-6 pb-4 pt-6">
        <div className="flex flex-col gap-1">
          <h1 className="t-title">Queue</h1>
          <p className="text-label-2 tnum">
            {rows ? `${shown.length} cases · ${counts.REGRESSED} regressed · ${counts.NEW} new` : "Loading"}
            {selected.size > 0 && ` · ${selected.size} selected`}
          </p>
        </div>
        <div className="flex-1" />
        <div role="radiogroup" aria-label="Time range" className="flex rounded-[8px] bg-bg-2 p-0.5">
          {[["recent", "Since last night"], ["all", "All"]].map(([key, label]) => (
            <button key={key} type="button" role="radio" aria-checked={scope === key}
                    onClick={() => { params.set("scope", key); setParams(params, { replace: true }); }}
                    className={`h-7 rounded-[6px] px-3 ${scope === key ? "bg-bg text-label font-semibold shadow-sm" : "text-label-2"}`}>
              {label}
            </button>
          ))}
        </div>
        <label className="flex h-7 items-center gap-2 rounded-[6px] border border-sep px-2.5 focus-within:border-accent">
          <span className="sr-only">Filter cases</span>
          <input ref={filterRef} value={filter} placeholder="Filter" aria-label="Filter cases"
                 onChange={(e) => { if (e.target.value) params.set("q", e.target.value); else params.delete("q"); setParams(params, { replace: true }); setCursor(0); }}
                 className="w-56 bg-transparent outline-none" />
          <Kbd>/</Kbd>
        </label>
      </div>

      {selected.size > 0 && <TriageBar selected={[...selected]} onDone={reload} onClear={() => setSelected(new Set())} />}

      {!rows && !error && (
        <div className="flex flex-col gap-2 border-t border-sep px-6 py-3">{Array.from({ length: 10 }, (_, i) => <Skeleton key={i} className="h-6" />)}</div>
      )}
      {error && <ErrorState title="The queue could not load" body={`${error}. Is the FlowMedic server running (make ui)?`} />}
      {rows && shown.length === 0 && (
        <EmptyState title="Nothing in this view" body={scope === "recent" ? "No cases arrived since last night. Switch to All to see every case." : "No case matches the filter."} />
      )}
      <div role="grid" aria-label="Cases" aria-rowcount={shown.length} className={`min-h-0 flex-1 flex-col border-t border-sep ${rows && shown.length ? "flex" : "hidden"}`}>
        <div role="rowgroup">
          <div role="row" className="t-caption grid items-center gap-3 border-b border-sep bg-bg-3 px-6 py-2 text-label-2" style={{ gridTemplateColumns: cols(hasOwner) }}>
            {["", "Case", "Design", "Stage", "Tag", "Signature bin", "Agent", "Confidence", ...(hasOwner ? ["Owner"] : []), "First seen", "Age"].map((h, i) => (
              <span key={i} role="columnheader">{h || <span className="sr-only">Selected</span>}</span>
            ))}
          </div>
        </div>
        <div ref={scroller} role="rowgroup" className="min-h-0 flex-1 overflow-auto" data-testid="queue-scroller" tabIndex={0} aria-label="Case list">
          <div role="presentation" style={{ height: v.getTotalSize(), position: "relative" }}>
            {v.getVirtualItems().map((item) => {
              const r = shown[item.index];
              const active = item.index === cursor;
              return (
                <div key={r.case_id} role="row" aria-selected={active} data-testid="queue-row"
                     onClick={() => navigate(`/run/${r.run_id}`)} onMouseEnter={() => setCursor(item.index)}
                     className={`absolute left-0 right-0 grid cursor-pointer items-center gap-3 border-b border-sep px-6 ${active ? "bg-accent-tint" : "hover:bg-bg-3"}`}
                     style={{ gridTemplateColumns: cols(hasOwner), height: item.size, transform: `translateY(${item.start}px)` }}>
                  <span role="gridcell">
                    <input type="checkbox" aria-label={`Select ${r.case_id}`} checked={selected.has(r.case_id)} onClick={(e) => e.stopPropagation()}
                           onChange={() => setSelected((s) => { const n = new Set(s); if (n.has(r.case_id)) n.delete(r.case_id); else n.add(r.case_id); return n; })} />
                  </span>
                  <span role="gridcell" className="mono truncate text-[12px]">{r.case_id}</span>
                  <span role="gridcell" className="truncate text-label-2">{r.design}</span>
                  <span role="gridcell" className="text-label-2">{r.stage || "–"}</span>
                  <span role="gridcell">
                    <span title={r.duplicate_of ? `Duplicate of ${r.duplicate_of}` : r.waived ? `Waived: ${r.waived}` : undefined}>
                      <Tag tone={r.tag === "REGRESSED" ? "err" : "neutral"}>{r.duplicate_of ? "DUPLICATE" : r.tag}</Tag>
                    </span>
                  </span>
                  <span role="gridcell" className="t-caption truncate text-label-2" title={r.bin || r.signature}>{sigLabel(r.bin || r.signature) || "–"}</span>
                  <span role="gridcell" className="truncate"><OutcomeGlyph outcome={r.outcome} /></span>
                  <span role="gridcell" className="capitalize text-label-2">{r.confidence || "–"}</span>
                  {hasOwner && <span role="gridcell" className="text-label-3">{r.owner || "–"}</span>}
                  <span role="gridcell" className="t-caption tnum text-label-2">{new Date(r.first_seen * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
                  <span role="gridcell" className="t-caption tnum text-label-2">{age(r.age_s)}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
