// ⌘K: go to a case (by title or id), a view, or switch theme. Files and signals of the open case
// are added by the case view through `useCaseIndex` (see views/case).
import { useState, type ReactNode } from "react";
import { Command } from "cmdk";
import { useNavigate } from "react-router-dom";
import { useData } from "../lib/data";
import { statusOf } from "../lib/status";
import { useTheme } from "../lib/theme";
import { useCaseIndex } from "../lib/caseIndex";
import { Dot } from "../ui/kit";

export function CommandSearch({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const { rows } = useData();
  const [, setTheme] = useTheme();
  const index = useCaseIndex();
  const [q, setQ] = useState("");
  const go = (to: string) => { onClose(); navigate(to); };
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/15 pt-[12vh]" onClick={onClose}>
      <div onClick={(e) => e.stopPropagation()} className="w-[600px] max-w-[92vw] overflow-hidden rounded-[11px] bg-win"
           style={{ boxShadow: "var(--fm-shadow)" }}>
        <Command label="Go to case, signal, file" loop onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}>
          <Command.Input autoFocus value={q} onValueChange={setQ} placeholder="Go to case, signal, file" aria-label="Search"
                         className="h-11 w-full border-b border-sep bg-transparent px-4 text-[14px] text-t1 outline-none placeholder:text-t3" />
          <Command.List className="max-h-[380px] overflow-auto p-1.5">
            <Command.Empty className="p-4 text-[13px] text-t3">No match.</Command.Empty>
            {index && (index.signals.length > 0 || index.files.length > 0) && (
              <Command.Group heading={`In ${index.caseId}`} className="px-1 py-1 text-[11px] font-semibold text-t3">
                {index.signals.slice(0, 300).map((s) => (
                  <Item key={`s:${s.name}`} value={`signal ${s.name}`} onSelect={() => { onClose(); index.openSignal(s.name); }}>
                    <span className="mono text-[12.5px]">{s.name}</span><span className="text-t3">signal · {s.module}</span>
                  </Item>
                ))}
                {index.files.map((f) => (
                  <Item key={`f:${f}`} value={`file ${f}`} onSelect={() => { onClose(); index.openFile(f); }}>
                    <span className="mono text-[12.5px]">{f}</span><span className="text-t3">file</span>
                  </Item>
                ))}
              </Command.Group>
            )}
            <Command.Group heading="Cases" className="px-1 py-1 text-[11px] font-semibold text-t3">
              {(rows || []).slice(0, 500).map((r) => (
                <Item key={r.case_id} value={`${r.case_id} ${r.title} ${r.design}`} onSelect={() => go(`/run/${r.run_id}`)}>
                  <span className="flex min-w-0 items-center gap-2"><Dot tone={statusOf(r).tone} /><span className="truncate">{r.title || r.case_id}</span></span>
                  <span className="mono shrink-0 text-[11px] text-t3">{r.case_id}</span>
                </Item>
              ))}
            </Command.Group>
            <Command.Group heading="Views" className="px-1 py-1 text-[11px] font-semibold text-t3">
              <Item value="review inbox" onSelect={() => go("/?inbox=review")}>Review</Item>
              <Item value="performance reliability" onSelect={() => go("/performance")}>Performance</Item>
              <Item value="audit log" onSelect={() => go("/audit")}>Audit</Item>
              <Item value="theme system" onSelect={() => { setTheme("system"); onClose(); }}>Theme: follow system</Item>
              <Item value="theme light" onSelect={() => { setTheme("light"); onClose(); }}>Theme: light</Item>
              <Item value="theme dark" onSelect={() => { setTheme("dark"); onClose(); }}>Theme: dark</Item>
            </Command.Group>
          </Command.List>
        </Command>
      </div>
    </div>
  );
}

function Item({ children, onSelect, value }: { children: ReactNode; onSelect: () => void; value: string }) {
  return (
    <Command.Item value={value} onSelect={onSelect}
                  className="flex h-8 cursor-pointer items-center justify-between gap-3 rounded-[6px] px-2.5 text-[13px] text-t1 data-[selected=true]:bg-sel">
      {children}
    </Command.Item>
  );
}
