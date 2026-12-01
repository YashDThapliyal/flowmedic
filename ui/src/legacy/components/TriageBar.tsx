// Bulk triage for the selected queue rows (13B): assign owner, mark duplicate, waive with a reason,
// comment. Keys while rows are selected: o owner, d duplicate, w waive, c comment, Esc cancel.
// Every action is recorded in the audit log on the server.
import { useEffect, useRef, useState } from "react";
import { triageApi, type TriageAction } from "../lib/api";
import { Button } from "./ui";

const ACTIONS: { key: string; action: TriageAction; label: string; placeholder: string }[] = [
  { key: "o", action: "assign", label: "Assign owner", placeholder: "Owner (name or handle)" },
  { key: "d", action: "duplicate", label: "Mark duplicate", placeholder: "Duplicate of case id" },
  { key: "w", action: "waive", label: "Waive", placeholder: "Reason (required)" },
  { key: "c", action: "comment", label: "Comment", placeholder: "Comment" },
];

export function TriageBar({ selected, onDone, onClear }: { selected: string[]; onDone: () => void; onClear: () => void }) {
  const [open, setOpen] = useState<TriageAction | null>(null);
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest("input, textarea, select") || e.metaKey || e.ctrlKey) return;
      const a = ACTIONS.find((x) => x.key === e.key);
      if (a) { e.preventDefault(); setOpen(a.action); setValue(""); setError(""); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => { if (open) input.current?.focus(); }, [open]);

  const apply = async () => {
    if (!open) return;
    setBusy(true); setError("");
    try {
      await triageApi.act(open, selected, value);
      setOpen(null); setValue(""); onDone();
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  };
  const current = ACTIONS.find((a) => a.action === open);

  return (
    <div role="toolbar" aria-label="Triage selected cases" data-testid="triage-bar"
         className="flex flex-wrap items-center gap-2 border-t border-sep bg-bg-3 px-6 py-2">
      <span className="t-caption tnum mr-2 text-label-2">{selected.length} selected</span>
      {open && current ? (
        <form className="flex flex-1 items-center gap-2" onSubmit={(e) => { e.preventDefault(); apply(); }}>
          <label className="t-caption text-label-2" htmlFor="triage-value">{current.label}</label>
          <input id="triage-value" ref={input} value={value} onChange={(e) => setValue(e.target.value)} placeholder={current.placeholder}
                 onKeyDown={(e) => { if (e.key === "Escape") { setOpen(null); setError(""); } }}
                 className="h-7 w-72 rounded-[6px] border border-sep bg-bg px-2.5 outline-none focus:border-accent" />
          <Button type="submit" variant="primary" disabled={busy || !value.trim()}>Apply</Button>
          <Button onClick={() => { setOpen(null); setError(""); }}>Cancel</Button>
          {error && <span className="t-caption text-err" role="alert">{error}</span>}
        </form>
      ) : (
        <>
          {ACTIONS.map((a) => (
            <Button key={a.action} onClick={() => { setOpen(a.action); setValue(""); }} aria-keyshortcuts={a.key}>
              {a.label} <span className="t-caption mono text-label-3">{a.key}</span>
            </Button>
          ))}
          <Button variant="ghost" onClick={onClear}>Clear selection</Button>
        </>
      )}
    </div>
  );
}
