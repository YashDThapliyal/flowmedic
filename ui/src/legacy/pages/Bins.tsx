// Signature bins (13B): failures grouped by signature, with size and purity signals (share of
// members on the most common failing stage and agent outcome, and how many designs the bin spans).
// Merge selected bins or move a case to its own bin by hand; both are triage actions in the audit log.
import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { sigLabel, triageApi, type Bin } from "../lib/api";
import { Button, ErrorState, Skeleton, Tag } from "../components/ui";

const pct = (x: number) => `${Math.round(x * 100)}%`;

export function Bins() {
  const [bins, setBins] = useState<Bin[] | null>(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [openBin, setOpenBin] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [moving, setMoving] = useState<{ caseId: string; to: string } | null>(null);
  const [msg, setMsg] = useState("");

  const load = () => triageApi.bins().then((d) => setBins(d.bins)).catch((e) => setError(String(e.message || e)));
  useEffect(() => { load(); }, []);

  const rebin = async (caseIds: string[], to: string) => {
    setMsg("");
    try { await triageApi.act("rebin", caseIds, to); setPicked(new Set()); setName(""); setMoving(null); await load(); }
    catch (e) { setMsg(String((e as Error).message || e)); }
  };
  if (error) return <ErrorState title="Signature bins could not load" body={error} />;
  const mergeIds = (bins || []).filter((b) => picked.has(b.bin)).flatMap((b) => b.members.map((m) => m.case_id));

  return (
    <div className="h-full overflow-auto" tabIndex={0} aria-label="Signature bins">
      <div className="flex flex-col gap-4 px-6 py-6">
        <header className="flex flex-wrap items-end gap-4">
          <div className="flex flex-col gap-1">
            <h1 className="t-title">Signature bins</h1>
            <p className="text-label-2">Failures grouped by normalized signature. Purity: how many members share the most common stage and agent outcome.</p>
          </div>
          <div className="flex-1" />
          {picked.size > 1 && (
            <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) rebin(mergeIds, name.trim()); }}>
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder={`Name for ${picked.size} merged bins`} aria-label="Merged bin name"
                     className="h-7 w-64 rounded-[6px] border border-sep bg-bg px-2.5 outline-none focus:border-accent" />
              <Button type="submit" variant="primary" disabled={!name.trim()}>Merge {mergeIds.length} cases</Button>
            </form>
          )}
        </header>
        {msg && <p className="t-caption text-err" role="alert">{msg}</p>}
        {!bins ? <Skeleton className="h-96" /> : (
          <table className="w-full border-collapse text-left">
            <thead className="t-caption border-y border-sep bg-bg-3 text-label-2">
              <tr>
                <th className="w-8 py-2 pl-2 font-normal"><span className="sr-only">Select</span></th>
                <th className="py-2 pr-4 font-normal">Bin</th>
                <th className="py-2 pr-4 text-right font-normal">Cases</th>
                <th className="py-2 pr-4 font-normal">Stage purity</th>
                <th className="py-2 pr-4 font-normal">Outcome purity</th>
                <th className="py-2 font-normal">Designs</th>
              </tr>
            </thead>
            <tbody>
              {bins.map((b) => (
                <Fragment key={b.bin}>
                  <tr className="border-b border-sep" data-testid="bin-row">
                    <td className="py-1.5 pl-2">
                      <input type="checkbox" aria-label={`Select bin ${b.bin}`} checked={picked.has(b.bin)}
                             onChange={() => setPicked((s) => { const n = new Set(s); if (n.has(b.bin)) n.delete(b.bin); else n.add(b.bin); return n; })} />
                    </td>
                    <td className="max-w-[520px] py-1.5 pr-4">
                      <button type="button" aria-expanded={openBin === b.bin} onClick={() => setOpenBin(openBin === b.bin ? null : b.bin)}
                              className="mono block w-full truncate text-left text-[12px] hover:text-accent" title={b.bin}>{sigLabel(b.bin)}</button>
                      {b.manual && <Tag>edited by hand</Tag>}
                    </td>
                    <td className="tnum py-1.5 pr-4 text-right">{b.size}</td>
                    <td className="t-caption tnum whitespace-nowrap py-1.5 pr-4">{pct(b.stage_share)} {b.stage || "–"}</td>
                    <td className="t-caption tnum whitespace-nowrap py-1.5 pr-4">{pct(b.outcome_share)} {(b.outcome || "–").replace(/_/g, " ")}</td>
                    <td className="t-caption py-1.5 text-label-2">{b.designs.join(", ")}</td>
                  </tr>
                  {openBin === b.bin && b.members.map((m) => (
                    <tr key={m.case_id} className="border-b border-sep bg-bg-3">
                      <td />
                      <td className="py-1 pl-4 pr-4" colSpan={2}>
                        <Link to={`/run/${m.run_id}`} className="mono text-[12px] hover:text-accent">{m.case_id}</Link>
                        <span className="t-caption ml-2 text-label-2">{m.design} · {m.stage} · {m.outcome.replace(/_/g, " ")}{m.owner ? ` · ${m.owner}` : ""}</span>
                      </td>
                      <td className="py-1 pr-4" colSpan={3}>
                        {moving?.caseId === m.case_id ? (
                          <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (moving.to.trim()) rebin([m.case_id], moving.to.trim()); }}>
                            <input autoFocus value={moving.to} onChange={(e) => setMoving({ ...moving, to: e.target.value })} placeholder="New bin name"
                                   aria-label="New bin name" className="h-7 w-56 rounded-[6px] border border-sep bg-bg px-2.5 outline-none focus:border-accent" />
                            <Button type="submit" disabled={!moving.to.trim()}>Move</Button>
                            <Button variant="ghost" onClick={() => setMoving(null)}>Cancel</Button>
                          </form>
                        ) : b.size > 1 && <Button variant="ghost" onClick={() => setMoving({ caseId: m.case_id, to: "" })}>Split into its own bin</Button>}
                      </td>
                    </tr>
                  ))}
                </Fragment>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
