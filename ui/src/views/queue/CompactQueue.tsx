// The 270px queue on case screens: "Review · N need you", Filter, and the same grouped list.
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { QueueRow } from "../../lib/api";
import { statusOf } from "../../lib/status";
import { rowsFor } from "../Review";
import { applyFilter, FailureQueue, NO_FILTER, type QueueFilter } from "./FailureQueue";
import { FilterButton } from "./QueueControls";
import { FeedbackLine } from "./FeedbackLine";

export function CompactQueue({ rows, current }: { rows: QueueRow[] | null; current: string }) {
  const navigate = useNavigate();
  const [filter, setFilter] = useState<QueueFilter>(NO_FILTER);
  const scoped = useMemo(() => {
    const base = rowsFor(rows || [], "review", "");
    const cur = (rows || []).find((r) => r.case_id === current);
    return applyFilter(cur && !base.includes(cur) ? [cur, ...base] : base, filter);
  }, [rows, current, filter]);
  const need = (rows || []).filter((r) => statusOf(r).needsYou).length;
  const open = (r: QueueRow) => navigate(`/run/${r.run_id}`);
  return (
    <FailureQueue compact rows={rows === null ? null : scoped} selected={current} onSelect={open} onOpen={open}
      header={
        <div className="flex items-center gap-2 px-4 pb-1 pt-4">
          <span className="text-[14px] font-semibold">Review</span>
          <span className="text-[13px] text-t3">{need} need you</span>
          <span className="flex-1" />
          <FilterButton iconOnly value={filter} onChange={setFilter} rows={rows || []} />
        </div>
      }
      footer={<FeedbackLine />} />
  );
}
