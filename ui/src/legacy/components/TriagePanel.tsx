// Per-case triage and tools (13B), collapsed by default in the inspector: owner, duplicate,
// waiver, comment thread, plus permalink, export bundle, suspect lines (git blame) and an
// "open in editor" link. Every triage action goes into the audit log.
import { useEffect, useState } from "react";
import { triageApi, type Blame, type RunView, type TriageAction, type TriageState } from "../lib/api";
import { Button } from "./ui";

const when = (ts: number) => new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

export function TriagePanel({ view }: { view: RunView }) {
  const caseId = view.case.case_id;
  const [state, setState] = useState<TriageState | null>(null);
  const [open, setOpen] = useState(false);
  const [blame, setBlame] = useState<Blame | null>(null);
  const [comment, setComment] = useState("");
  const [field, setField] = useState<{ action: TriageAction; value: string } | null>(null);
  const [msg, setMsg] = useState("");

  const load = () => triageApi.get(caseId).then(setState).catch(() => setState(null));
  useEffect(() => { if (open) { load(); triageApi.blame(view.run_id).then(setBlame).catch(() => setBlame(null)); } }, [open, caseId]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (action: TriageAction, value: string) => {
    setMsg("");
    try { await triageApi.act(action, [caseId], value); await load(); setField(null); setComment(""); }
    catch (e) { setMsg(String((e as Error).message || e)); }
  };
  const d = view.record.diagnosis;
  const editor = d?.file && view.work_dir ? `vscode://file/${view.work_dir}/${d.file}:${d.line || 1}` : "";

  return (
    <details className="group border-t border-sep pt-4" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} data-testid="triage-panel">
      <summary className="t-eyebrow cursor-pointer list-none">
        <span aria-hidden="true" className="mr-1 inline-block transition-transform group-open:rotate-90">›</span>
        Triage and tools{state?.owner ? ` · ${state.owner}` : ""}{state?.comments.length ? ` · ${state.comments.length} comments` : ""}
      </summary>
      <div className="mt-3 flex flex-col gap-4">
        {state && (
          <dl className="t-caption grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
            <dt className="text-label-2">Owner</dt>
            <dd>{state.owner ? <>{state.owner} <span className="text-label-3">by {state.assigned_by}, {state.assigned_at ? when(state.assigned_at) : ""}</span></> : "unassigned"}</dd>
            <dt className="text-label-2">Status</dt>
            <dd>{state.waived ? <>waived: {state.waived}</> : state.duplicate_of ? <>duplicate of <span className="mono">{state.duplicate_of}</span></> : "open"}</dd>
          </dl>
        )}
        {field ? (
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); act(field.action, field.value); }}>
            <input autoFocus value={field.value} onChange={(e) => setField({ ...field, value: e.target.value })} aria-label={field.action}
                   placeholder={field.action === "assign" ? "Owner" : field.action === "duplicate" ? "Duplicate of case id" : "Reason"}
                   className="h-7 min-w-0 flex-1 rounded-[6px] border border-sep bg-bg px-2.5 outline-none focus:border-accent" />
            <Button type="submit" disabled={!field.value.trim()}>Save</Button>
            <Button variant="ghost" onClick={() => setField(null)}>Cancel</Button>
          </form>
        ) : (
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setField({ action: "assign", value: "" })}>Assign</Button>
            <Button onClick={() => setField({ action: "duplicate", value: "" })}>Mark duplicate</Button>
            {state?.waived ? <Button onClick={() => act("unwaive", "")}>Reopen</Button> : <Button onClick={() => setField({ action: "waive", value: "" })}>Waive</Button>}
          </div>
        )}

        <section aria-label="Comments" className="flex flex-col gap-2">
          {(state?.comments || []).map((c, i) => (
            <div key={i} className="flex flex-col">
              <span className="t-caption text-label-2">{c.actor} · {when(c.ts)}</span>
              <span className="t-readable whitespace-pre-wrap">{c.text}</span>
            </div>
          ))}
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (comment.trim()) act("comment", comment); }}>
            <input value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Add a comment" aria-label="Add a comment"
                   className="h-7 min-w-0 flex-1 rounded-[6px] border border-sep bg-bg px-2.5 outline-none focus:border-accent" />
            <Button type="submit" disabled={!comment.trim()}>Post</Button>
          </form>
          {msg && <span className="t-caption text-err" role="alert">{msg}</span>}
        </section>

        <section aria-label="Case tools" className="flex flex-wrap gap-2">
          <Button onClick={() => navigator.clipboard?.writeText(window.location.href).then(() => setMsg("Permalink copied."))}>Copy permalink</Button>
          <a href={`/api/runs/${encodeURIComponent(view.run_id)}/export`} download
             className="inline-flex h-7 items-center rounded-[6px] border border-sep px-2.5 text-label hover:bg-bg-2">Export bundle</a>
          {editor && <a href={editor} className="inline-flex h-7 items-center rounded-[6px] border border-sep px-2.5 text-label hover:bg-bg-2">Open in editor</a>}
        </section>

        {blame?.available && blame.lines && (
          <section aria-label="Suspect lines" className="flex flex-col gap-1">
            <span className="t-caption text-label-2">Suspect lines (git blame on <span className="mono">{blame.file}</span>)</span>
            <ul className="mono flex flex-col text-[11px] leading-[18px]">
              {blame.lines.map((l) => (
                <li key={l.line} className={`flex gap-2 rounded-[4px] px-1.5 ${l.cited ? "bg-err-tint" : ""}`} title={`${l.summary || ""} (${l.author || ""})`}>
                  <span className="text-label-3">{l.commit}</span><span className="tnum w-10 shrink-0 text-right text-label-3">{l.line}</span>
                  <span className="truncate">{l.text}</span>
                </li>
              ))}
            </ul>
            <span className="t-caption text-label-3">{blame.note}</span>
          </section>
        )}
      </div>
    </details>
  );
}
