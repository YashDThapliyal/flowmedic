// 01 Review: "What needs my attention?" Navigator | wide queue with the headline | selected case.
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import type { QueueRow } from "../lib/api";
import { useData } from "../lib/data";
import { usePlace } from "../lib/layout";
import { INBOXES, statusOf, type Inbox } from "../lib/status";
import { useToolbar } from "../lib/toolbar";
import { Dot, Empty } from "../ui/kit";
import { FeedbackLine } from "./queue/FeedbackLine";
import { Pane } from "../ui/Pane";
import { applyFilter, FailureQueue, NO_FILTER, type QueueFilter } from "./queue/FailureQueue";
import { FilterButton, RunButton } from "./queue/QueueControls";
import { CaseSummary } from "./review/CaseSummary";

const ATTENTION = new Set(["review", "input", "investigating", "approved", "rejected", "notrepro"]);

export function greeting(now = new Date()): string {
  const h = now.getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

/** Rows for the navigator selection: an inbox, a design, everything, or (default) the cases that
 *  involve you, which excludes recorded benchmark runs nobody has acted on. */
export function rowsFor(rows: QueueRow[], inbox: string, design: string): QueueRow[] {
  if (design) return rows.filter((r) => r.design === design);
  if (inbox === "all") return rows;
  if (inbox && inbox !== "review") return rows.filter((r) => statusOf(r).key === inbox);
  return rows.filter((r) => ATTENTION.has(statusOf(r).key));
}

export function Review() {
  usePlace("home");
  const { rows, error, health } = useData();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const inbox = params.get("inbox") || "review";
  const design = params.get("design") || "";
  const [filter, setFilter] = useState<QueueFilter>(NO_FILTER);
  const scoped = useMemo(() => applyFilter(rowsFor(rows || [], inbox, design), filter), [rows, inbox, design, filter]);
  const selectedId = params.get("case") || "";
  const selected = scoped.find((r) => r.case_id === selectedId) || scoped.find((r) => statusOf(r).needsYou) || scoped[0];
  const title = design || (inbox === "all" ? "All cases" : INBOXES.find((b) => b.key === inbox)?.label || "Review");
  useToolbar(title);

  useEffect(() => {
    if (selected && selected.case_id !== selectedId) {
      const p = new URLSearchParams(params);
      p.set("case", selected.case_id);
      setParams(p, { replace: true });
    }
  }, [selected?.case_id]); // eslint-disable-line react-hooks/exhaustive-deps

  const select = (r: QueueRow) => { const p = new URLSearchParams(params); p.set("case", r.case_id); setParams(p, { replace: true }); };
  const open = (r: QueueRow) => navigate(`/run/${r.run_id}?tab=evidence`);

  return (
    <>
      <Pane id="queue-wide" side="left" width={420} min={320} max={560} label="Failure queue">
        <FailureQueue rows={rows === null ? null : scoped} selected={selected?.case_id || ""} onSelect={select} onOpen={open}
          header={<>
            {inbox === "review" && !design ? <Attention rows={rows || []} user={health?.user || ""} />
              : <div className="px-6 pb-3 pt-6"><div className="text-[22px] font-bold tracking-[-0.4px]">{title}</div>
                  <div className="t-meta mt-1">{scoped.length} case{scoped.length === 1 ? "" : "s"}</div></div>}
            <div className="mx-[22px] mb-2.5 h-px bg-sep" />
            <div className="flex items-center gap-2 px-[22px] pb-1.5">
              <span className="text-[12px] text-t3">Grouped by failure signature</span>
              <span className="flex-1" />
              <RunButton preselect={selected ? [selected.case_id] : []} />
              <FilterButton value={filter} onChange={setFilter} rows={rows || []} />
            </div>
          </>}
          empty={<Empty title={error ? "The queue could not load" : "Nothing here"}
                        body={error || (inbox === "review" ? "No case involves you yet. Start live runs with Run…, or browse every case." : "No cases match.")}
                        action={inbox !== "all" ? <Link to="/?inbox=all" className="text-[13px]">Show all cases</Link> : undefined} />}
          footer={<QueueFooter rows={rows || []} inbox={inbox} design={design} />} />
      </Pane>
      <main aria-label="Case summary" className="min-w-0 flex-1 overflow-auto bg-panel">
        {selected ? <CaseSummary key={selected.run_id} row={selected} /> : null}
      </main>
    </>
  );
}

function Attention({ rows, user }: { rows: QueueRow[]; user: string }) {
  const counts = rows.reduce((acc, r) => { const k = statusOf(r).key; acc[k] = (acc[k] || 0) + 1; return acc; }, {} as Record<string, number>);
  const review = counts.review || 0;
  const input = counts.input || 0;
  const need = review + input;
  const started = rows.filter((r) => r.condition === "live").sort((a, b) => b.last_run - a.last_run)[0];
  const when = started ? new Date(started.last_run * 1000).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" }) : "";
  return (
    <div className="px-6 pb-[18px] pt-[26px]">
      <div className="text-[14px] text-t2">{greeting()}{user ? `, ${user}` : ""}</div>
      <div className="mt-1 text-[30px] font-bold leading-[1.15] tracking-[-0.6px]">
        {need ? `${need} need${need === 1 ? "s" : ""} your attention` : "Nothing needs your attention"}
      </div>
      <div className="mt-3.5 flex flex-col gap-1.5 text-[13.5px]">
        {review > 0 && <div className="flex items-center gap-2"><Dot tone="warn" size={8} /><span><b className="num">{review}</b> verified fix{review === 1 ? "" : "es"} ready to review</span></div>}
        {input > 0 && <div className="flex items-center gap-2"><Dot tone="warn" size={8} /><span><b className="num">{input}</b> decision{input === 1 ? "" : "s"} only you can make</span></div>}
      </div>
      <div className="mt-3 text-[12px] leading-[1.5] text-t3">
        {started ? `Latest run you started: ${when}` : "No live runs started from here yet"}
        {` · ${counts.investigating || 0} still investigating · ${counts.approved || 0} approved`}
      </div>
    </div>
  );
}

function QueueFooter({ rows, inbox, design }: { rows: QueueRow[]; inbox: string; design: string }) {
  const hidden = inbox === "review" && !design ? rows.filter((r) => !ATTENTION.has(statusOf(r).key)).length : 0;
  return (
    <>
      {hidden > 0 && (
        <div className="border-t border-sep px-[22px] py-2 text-[12px] text-t3">
          {hidden} recorded run{hidden === 1 ? "" : "s"} hidden · <Link to="/?inbox=all" className="underline">Show all</Link>
        </div>
      )}
      <FeedbackLine />
    </>
  );
}

export type { Inbox };
