// The Review screen's right pane: the selected case at a glance, with its investigation path.
import { Check, CornerDownLeft, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import type { QueueRow } from "../../lib/api";
import { useData } from "../../lib/data";
import { useOrigin } from "../../lib/origin";
import { failureKind } from "../../lib/titles";
import { Button, Inline, Kbd, Skeleton } from "../../ui/kit";
import { InvestigationPath } from "../case/InvestigationPath";
import { useCase } from "../case/useCase";

export function CaseSummary({ row }: { row: QueueRow }) {
  const navigate = useNavigate();
  const { health } = useData();
  const { view, evidence, error } = useCase(row.run_id);
  const [origin] = useOrigin(row.run_id, evidence?.path.divergence, health?.docker ?? null);
  const diag = view?.record.diagnosis;
  const headline = evidence?.headline || row.title;
  const verify = view?.gate.items.find((i) => i.key === "verify");
  const open = (tab: string, n?: number) => navigate(`/run/${row.run_id}?tab=${tab}${n ? `&ev=${n}` : ""}`);

  return (
    <div className="max-w-[760px] px-10 pt-[34px]">
      <div className="flex items-center gap-1.5 text-[12px] text-t3">
        <span>{row.design}</span><span aria-hidden="true">·</span><span>{failureKind(row.stage)}</span>
        <span aria-hidden="true">·</span><span className="mono">{row.case_id}</span>
      </div>
      <h2 className="t-headline mb-3 mt-2.5"><Inline text={headline} /></h2>
      {error && <div className="text-[13px] text-bad">{error}</div>}
      {!view && !error && <><Skeleton className="mb-2 h-4 w-48" /><Skeleton className="h-16 w-full" /></>}
      {view && verify && verify.status !== "pending" && (
        <span className={`inline-flex items-center gap-1.5 text-[13px] font-medium ${verify.status === "ok" ? "text-ok" : "text-bad"}`}>
          {verify.status === "ok" ? <Check size={14} strokeWidth={2.4} aria-hidden="true" /> : <X size={14} strokeWidth={2.4} aria-hidden="true" />}
          {verify.label}
        </span>
      )}
      {view && evidence?.explanation && (
        <p className="mt-[18px] text-[14px] leading-[1.6] text-t2"><Inline text={evidence.explanation} /></p>
      )}
      {view && !diag && view.record.reason && <p className="mt-[18px] text-[14px] leading-[1.6] text-t2">{view.record.reason}</p>}
      {evidence && (
        <div className="mt-6">
          <InvestigationPath path={evidence.path} origin={origin} selected={null} onSelect={(n) => open("evidence", n)} />
        </div>
      )}
      <div className="mt-7 flex items-center gap-3">
        <Button variant="primary" size="lg" onClick={() => open("evidence")}>Open Investigation</Button>
        {view?.record.diff && <Button size="lg" onClick={() => open("diff")}>Review Fix</Button>}
        <span className="ml-1 flex items-center gap-1 text-[12px] text-t3">
          <Kbd><CornerDownLeft size={10} aria-hidden="true" /></Kbd> open · <Kbd>↑↓</Kbd> move
        </span>
      </div>
    </div>
  );
}
