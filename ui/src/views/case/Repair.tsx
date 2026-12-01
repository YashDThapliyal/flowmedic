// 04 Repair review: "What changed? Can I trust it?" The focal point is the unified diff (with a
// side-by-side toggle, two line-number columns, more context on demand, and an annotation linking
// the change to evidence), then Checks and Visible tests before and with the fix.
import { useEffect, useMemo, useState } from "react";
import { Check, GitBranch, X } from "lucide-react";
import { api, type Checks, type Evidence, type EvidenceItem, type RunView } from "../../lib/api";
import { parseDiff, sideBySide, type DiffFile, type DiffRow, type Hunk } from "../../lib/diff";
import { highlightVerilog } from "../../lib/verilog";
import { EvidenceBadge, Segmented } from "../../ui/kit";

const WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];
const count = (k: number, noun: string) => `${k <= 10 ? WORDS[k] : k} ${noun}${k === 1 ? "" : "s"}`;

export function Repair({ view, evidence, onSelect, selected }:
  { view: RunView; evidence: Evidence | null; onSelect: (item: EvidenceItem) => void; selected: number | null }) {
  const files = useMemo(() => parseDiff(view.record.diff || ""), [view.record.diff]);
  const [mode, setMode] = useState<"unified" | "split">("unified");
  const lines = files.reduce((a, f) => a + Math.max(f.added, f.removed), 0);
  const blast = view.gate.items.find((i) => i.key === "blast");
  const modules = blast?.detail.match(/modules: (.*)$/)?.[1]?.split(", ").filter(Boolean) || [];
  const tbOk = view.gate.items.find((i) => i.key === "tb")?.status === "ok";
  if (!files.length) {
    return <div className="px-11 pt-10"><h2 className="t-headline">No repair proposed</h2>
      <p className="mt-3 text-[14px] text-t2">{view.record.patch_error || view.record.reason || "The agent did not propose a fix for this run."}</p></div>;
  }
  return (
    <div className="pb-16">
      <header className="border-b border-sep px-11 pb-6 pt-[30px]">
        <div className="flex items-center gap-1.5 text-[12px] text-t3"><span className="mono">{view.case.case_id}</span><span aria-hidden="true">·</span><span>Proposed repair</span></div>
        <h2 className="t-headline mt-2.5">{count(lines, "line")} change{lines === 1 ? "s" : ""} in {files.map((f) => f.path.split("/").pop()).join(", ")}.</h2>
        <p className="mt-2 text-[14.5px] text-t2">
          {count(files.length, "file")}{modules.length ? `, ${count(modules.length, "module").toLowerCase()}` : ""}. {tbOk ? "The testbench was not modified." : "The repair touched the testbench."}
        </p>
      </header>
      <div className="px-11 pt-7">
        {files.map((f) => (
          <FileDiff key={f.path} file={f} mode={mode} setMode={setMode} runId={view.run_id} modules={modules}
                    items={evidence?.items || []} selected={selected} onSelect={onSelect} />
        ))}
        <div className="mt-8 grid grid-cols-2 gap-10">
          <ChecksTable before={view.record.initial_checks} after={view.record.final_checks} verifyLabel={view.gate.items.find((i) => i.key === "verify")?.label || ""} />
          <TestsTable tests={view.tests || []} before={view.record.initial_checks} after={view.record.final_checks} />
        </div>
      </div>
    </div>
  );
}

function FileDiff({ file, mode, setMode, runId, modules, items, selected, onSelect }: {
  file: DiffFile; mode: "unified" | "split"; setMode: (m: "unified" | "split") => void; runId: string; modules: string[];
  items: EvidenceItem[]; selected: number | null; onSelect: (item: EvidenceItem) => void;
}) {
  const [extra, setExtra] = useState(0);
  const [base, setBase] = useState<string[] | null>(null);
  useEffect(() => {
    if (!extra || base) return;
    api.file(runId, file.path, "base").then((r) => setBase(r.text.split("\n"))).catch(() => setBase([]));
  }, [extra, base, runId, file.path]);
  return (
    <section aria-label={`Diff of ${file.path}`} className="overflow-hidden rounded-[10px] border border-sep">
      <div className="flex items-center gap-2.5 border-b border-sep px-4 py-2.5">
        <GitBranch size={14} className="text-t3" aria-hidden="true" />
        <span className="mono text-[13.5px] font-semibold">{file.path}</span>
        <span className="text-[13px] text-t3">1 file{modules.length ? ` · ${modules.length} module${modules.length === 1 ? "" : "s"}` : ""}</span>
        <span className="text-[13px] font-medium text-ok num">+{file.added}</span>
        <span className="text-[13px] font-medium text-bad num">−{file.removed}</span>
        <span className="flex-1" />
        <Segmented label="Diff layout" value={mode} onChange={setMode} options={[{ value: "unified", label: "Unified" }, { value: "split", label: "Side by Side" }]} />
      </div>
      {file.hunks.map((h, i) => {
        const rows = withContext(h, extra, base);
        const note = items.find((it) => it.file === file.path && it.line && it.line >= h.oldStart && it.line < h.oldStart + Math.max(1, h.oldLen))
          || items.find((it) => it.kind === "fact");
        const mod = h.section.match(/module\s+(\w+)/)?.[1] || modules[0] || "";
        const last = rows.filter((r) => r.old !== null).at(-1)?.old ?? h.oldStart;
        return (
          <div key={i}>
            <div className="flex items-center gap-3 bg-panel px-4 py-2 text-[13px]">
              <span className="mono text-t3">@@ {mod ? `${mod} · ` : ""}lines {rows[0]?.old ?? h.oldStart}–{last} @@</span>
              <button type="button" onClick={() => setExtra((x) => x + 6)} className="text-acc hover:underline">Show more context</button>
            </div>
            {mode === "unified" ? <Unified rows={rows} /> : <Split rows={rows} />}
            {note && (
              <div className="px-4 pb-4 pt-1 pl-[150px]">
                <button type="button" onClick={() => onSelect(note)}
                        className={`inline-flex max-w-[720px] items-baseline gap-2.5 rounded-[7px] px-3 py-2 text-left text-[13px] leading-[1.45] ${note.n === selected ? "bg-acc-bg" : "bg-sig-bg"}`}>
                  <EvidenceBadge n={note.n} selected={note.n === selected} />
                  <span>{note.text}</span>
                </button>
              </div>
            )}
          </div>
        );
      })}
    </section>
  );
}

function withContext(h: Hunk, extra: number, base: string[] | null): DiffRow[] {
  if (!extra || !base?.length) return h.rows;
  const before: DiffRow[] = [];
  for (let k = Math.max(1, h.oldStart - extra); k < h.oldStart; k++) before.push({ kind: "ctx", old: k, new: h.newStart - (h.oldStart - k), text: base[k - 1] ?? "" });
  const oldEnd = h.oldStart + h.oldLen;
  const newEnd = h.newStart + h.newLen;
  const after: DiffRow[] = [];
  for (let k = 0; k < extra && oldEnd + k <= base.length; k++) after.push({ kind: "ctx", old: oldEnd + k, new: newEnd + k, text: base[oldEnd + k - 1] ?? "" });
  return [...before, ...h.rows, ...after];
}

const rowBg = (k: DiffRow["kind"]) => (k === "del" ? "bg-del-bg text-del-fg" : k === "add" ? "bg-add-bg text-add-fg" : "");

function Unified({ rows }: { rows: DiffRow[] }) {
  return (
    <div className="mono overflow-x-auto py-1 text-[13px] leading-[1.75]" role="table" aria-label="Unified diff">
      {rows.map((r, i) => (
        <div key={i} role="row" className={`flex ${rowBg(r.kind)}`}>
          <span role="cell" className={`w-[60px] shrink-0 select-none pr-3 text-right num ${r.kind === "ctx" ? "text-gutter" : ""}`}>{r.old ?? ""}</span>
          <span role="cell" className={`w-[60px] shrink-0 select-none pr-3 text-right num ${r.kind === "ctx" ? "text-gutter" : ""}`}>{r.new ?? ""}</span>
          <span role="cell" className="w-6 shrink-0 select-none text-center" aria-label={r.kind === "del" ? "removed" : r.kind === "add" ? "added" : undefined}>
            {r.kind === "del" ? "−" : r.kind === "add" ? "+" : ""}
          </span>
          <span role="cell" className="whitespace-pre pr-6">{r.kind === "ctx" ? highlightVerilog(r.text) : r.text}</span>
        </div>
      ))}
    </div>
  );
}

function Split({ rows }: { rows: DiffRow[] }) {
  const pairs = sideBySide(rows);
  const cell = (r: DiffRow | null, side: "old" | "new") => (
    <div className={`flex min-w-0 flex-1 ${r ? rowBg(r.kind) : "bg-fill"}`}>
      <span className={`w-[56px] shrink-0 select-none pr-3 text-right num ${!r || r.kind === "ctx" ? "text-gutter" : ""}`}>{r ? (side === "old" ? r.old : r.new) ?? "" : ""}</span>
      <span className="truncate whitespace-pre pr-4">{r ? (r.kind === "ctx" ? highlightVerilog(r.text) : r.text) : ""}</span>
    </div>
  );
  return (
    <div className="mono py-1 text-[13px] leading-[1.75]" aria-label="Side-by-side diff">
      {pairs.map((p, i) => <div key={i} className="flex">{cell(p.left, "old")}<div className="w-px shrink-0 bg-sep" />{cell(p.right, "new")}</div>)}
    </div>
  );
}

function Mark({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 ${ok ? "text-ok" : "text-bad"}`}>
      {ok ? <Check size={14} strokeWidth={2.4} aria-hidden="true" /> : <X size={14} strokeWidth={2.4} aria-hidden="true" />}{children}
    </span>
  );
}

function ChecksTable({ before, after, verifyLabel }: { before?: Checks; after?: Checks; verifyLabel: string }) {
  const seeds = verifyLabel.match(/on (\d+ of \d+ seeds)/)?.[1];
  const rows: [string, "lint" | "sim" | "synth"][] = [["Lint · Verilator", "lint"], ["Simulation · Icarus", "sim"], ["Synthesis · Yosys", "synth"]];
  const failing = (c?: Checks) => (c?.failed_tests?.length ? `${c.failed_tests.length} test${c.failed_tests.length === 1 ? "" : "s"} failing` : "Fail");
  return (
    <section>
      <h3 className="t-section mb-3 text-[17px]">Checks</h3>
      <table className="w-full text-[14px]">
        <thead><tr className="border-b border-sep text-left text-[12.5px] text-t3"><th className="pb-2 font-medium">Check</th><th className="pb-2 font-medium">Before</th><th className="pb-2 font-medium">With fix</th></tr></thead>
        <tbody>
          {rows.map(([label, k]) => {
            const b = before?.[k];
            const a = after?.[k];
            return (
              <tr key={k} className="border-b border-sep">
                <td className="py-2.5">{label}</td>
                <td>{b ? <Mark ok={b.ok}>{b.ok ? "Pass" : k === "sim" ? failing(before) : "Fail"}</Mark> : <span className="text-t3">Not run</span>}</td>
                <td>{a ? <Mark ok={a.ok}>{a.ok ? (k === "sim" && seeds ? `Pass on ${seeds}` : "Pass") : k === "sim" ? failing(after) : "Fail"}</Mark> : <span className="text-t3">Not run</span>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

export function testState(name: string, c?: Checks): "pass" | "fail" | "none" {
  if (!c?.sim) return "none";
  if (c.failed_tests?.includes(name)) return "fail";
  if (c.sim.ok || (c.failed_tests && c.failed_tests.length > 0)) return "pass";
  return "none";
}

function TestsTable({ tests, before, after }: { tests: string[]; before?: Checks; after?: Checks }) {
  const named = [...new Set([...(before?.failed_tests || []), ...tests])];
  return (
    <section>
      <h3 className="t-section mb-3 text-[17px]">Visible tests</h3>
      {!named.length ? <p className="text-[13px] text-t3">Not loaded: this case does not list its tests.</p> : (
        <table className="w-full text-[14px]">
          <thead><tr className="border-b border-sep text-left text-[12.5px] text-t3"><th className="pb-2 font-medium">Test</th><th className="pb-2 font-medium">Before</th><th className="pb-2 font-medium">With fix</th></tr></thead>
          <tbody>
            {named.map((t) => {
              const b = testState(t, before);
              const a = testState(t, after);
              return (
                <tr key={t} className="border-b border-sep">
                  <td className="mono py-2.5 text-[13px]">{t}</td>
                  <td>{b === "none" ? <span className="text-t3">Not run</span> : <Mark ok={b === "pass"}>{b === "pass" ? "Pass" : "Fail"}</Mark>}</td>
                  <td>{a === "none" ? <span className="text-t3">Not run</span> : <Mark ok={a === "pass"}>{a === "pass" ? (b === "fail" ? "Pass · newly" : "Pass") : "Fail"}</Mark>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}
