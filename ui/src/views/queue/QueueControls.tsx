// The queue's Filter button and the "Run…" dialog that starts live runs on chosen cases.
import { useMemo, useState } from "react";
import { ListFilter, Play } from "lucide-react";
import { api, type QueueRow } from "../../lib/api";
import { useData } from "../../lib/data";
import { useFeedback } from "../../lib/feedback";
import { Button } from "../../ui/kit";
import { Popover } from "../../ui/Popover";
import { NO_FILTER, type QueueFilter } from "./FailureQueue";

const field = "h-7 w-full rounded-[6px] border border-btn-b bg-btn px-2 text-[12.5px] text-t1";

export function FilterButton({ value, onChange, rows, iconOnly = false }:
  { value: QueueFilter; onChange: (f: QueueFilter) => void; rows: QueueRow[]; iconOnly?: boolean }) {
  const stages = useMemo(() => [...new Set(rows.map((r) => r.stage).filter(Boolean))].sort(), [rows]);
  const tiers = useMemo(() => [...new Set(rows.map((r) => r.tier).filter(Boolean))].sort(), [rows]);
  const active = !!(value.stage || value.tier || value.text);
  return (
    <Popover trigger={(open, toggle) => iconOnly ? (
      <button type="button" aria-label="Filter" aria-expanded={open} onClick={toggle}
              className={`inline-flex size-7 items-center justify-center rounded-[6px] hover:bg-fill ${active ? "text-acc" : "text-t2"}`}>
        <ListFilter size={16} strokeWidth={1.7} aria-hidden="true" />
      </button>
    ) : (
      <Button size="sm" aria-expanded={open} onClick={toggle} className={active ? "text-acc" : ""}>
        <ListFilter size={13} strokeWidth={1.8} aria-hidden="true" />Filter{active ? " · on" : ""}
      </Button>
    )}>
      {(close) => (
        <div className="flex flex-col gap-2.5 text-[12px]">
          <label className="flex flex-col gap-1 text-t3">Text
            <input autoFocus className={field} value={value.text} placeholder="Title, case id or design"
                   onChange={(e) => onChange({ ...value, text: e.target.value })} />
          </label>
          <label className="flex flex-col gap-1 text-t3">First failing check
            <select className={field} value={value.stage} onChange={(e) => onChange({ ...value, stage: e.target.value })}>
              <option value="">Any</option>{stages.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-t3">Tier
            <select className={field} value={value.tier} onChange={(e) => onChange({ ...value, tier: e.target.value })}>
              <option value="">Any</option>{tiers.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
          <div className="flex justify-end gap-2 pt-1">
            <Button size="sm" variant="plain" onClick={() => { onChange(NO_FILTER); close(); }}>Clear</Button>
            <Button size="sm" variant="primary" onClick={close}>Done</Button>
          </div>
        </div>
      )}
    </Popover>
  );
}

/** Start live runs on selected cases. Each run verifies, then waits at review in the inbox. */
export function RunButton({ preselect = [] }: { preselect?: string[] }) {
  const { rows, refresh, health } = useData();
  const { say } = useFeedback();
  const [picked, setPicked] = useState<string[]>(preselect);
  const [q, setQ] = useState("");
  const [model, setModel] = useState<"dev" | "main">("dev");
  const [busy, setBusy] = useState(false);
  const capped = !!health && health.spend_usd >= health.cap_usd;
  const matches = (rows || []).filter((r) => !q || `${r.case_id} ${r.title}`.toLowerCase().includes(q.toLowerCase())).slice(0, 40);
  const start = async (close: () => void) => {
    setBusy(true);
    try {
      for (const id of picked) await api.startLive(id, model);
      say({ tone: "acc", body: <>Started {picked.length} live run{picked.length === 1 ? "" : "s"}. Each one waits for your review after it verifies.</> });
      setPicked([]);
      close();
      refresh();
    } catch (e: unknown) {
      say({ tone: "bad", body: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Popover width={360} trigger={(open, toggle) => (
      <Button size="sm" aria-expanded={open} onClick={toggle}><Play size={12} strokeWidth={2} aria-hidden="true" />Run…</Button>
    )}>
      {(close) => (
        <div className="flex flex-col gap-2.5 text-[12.5px]">
          <div className="t-section text-[13px]">Start live runs</div>
          <input autoFocus className={field} placeholder="Find a case" value={q} onChange={(e) => setQ(e.target.value)} />
          <div className="max-h-[200px] overflow-auto rounded-[6px] border border-sep">
            {matches.map((r) => (
              <label key={r.case_id} className="flex cursor-pointer items-center gap-2 px-2 py-1.5 hover:bg-fill">
                <input type="checkbox" checked={picked.includes(r.case_id)}
                       onChange={(e) => setPicked((p) => e.target.checked ? [...p, r.case_id] : p.filter((x) => x !== r.case_id))} />
                <span className="min-w-0 flex-1 truncate">{r.title || r.case_id}</span>
                <span className="mono shrink-0 text-[11px] text-t3">{r.case_id}</span>
              </label>
            ))}
          </div>
          <label className="flex items-center justify-between gap-2 text-t2">Model
            <select className={`${field} w-auto`} value={model} onChange={(e) => setModel(e.target.value as "dev" | "main")}>
              <option value="dev">Cheap model (dev)</option><option value="main">Main model</option>
            </select>
          </label>
          <div className="text-[11.5px] leading-snug text-t3">
            Live runs call the model API and cost money{health ? ` (spend $${health.spend_usd.toFixed(2)} of $${health.cap_usd.toFixed(2)} cap)` : ""}.
            {capped && <span className="text-bad"> The spend cap is reached.</span>}
          </div>
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="plain" onClick={close}>Cancel</Button>
            <Button size="sm" variant="primary" disabled={!picked.length || busy || capped} onClick={() => start(close)}>
              Start {picked.length || ""} run{picked.length === 1 ? "" : "s"}
            </Button>
          </div>
        </div>
      )}
    </Popover>
  );
}
