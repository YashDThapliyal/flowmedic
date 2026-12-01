// Navigator sidebar: inbox statuses with counts, designs, insights, and the Docker and spend footer.
import { BarChart3, History } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { useData } from "../lib/data";
import { INBOXES, inboxCounts } from "../lib/status";
import { Dot } from "../ui/kit";
import { Pane } from "../ui/Pane";

export function Navigator() {
  const { rows, health } = useData();
  const loc = useLocation();
  const [params] = useSearchParams();
  const home = loc.pathname === "/";
  const inbox = home ? params.get("inbox") || (params.get("design") ? "" : "review") : "";
  const design = home ? params.get("design") || "" : "";
  const counts = rows ? inboxCounts(rows) : null;
  const all = [...new Set((rows || []).map((r) => r.design).filter(Boolean))].sort();
  const designs = all.filter((d) => !d.startsWith("ext_"));
  const external = all.filter((d) => d.startsWith("ext_"));
  const [showExt, setShowExt] = useState(external.includes(design));

  const item = (on: boolean) =>
    `flex items-center gap-[9px] rounded-[6px] px-[9px] py-[5px] text-[13px] text-t1 hover:no-underline ${on ? "bg-sel font-semibold" : "hover:bg-fill"}`;
  return (
    <Pane id="navigator" side="left" width={200} min={160} max={300} label="Navigator" as="nav" className="bg-side px-2 py-2">
      <div className="t-label px-[9px] pb-[5px] pt-1">Inbox</div>
      {INBOXES.map((b) => (
        <Link key={b.key} to={`/?inbox=${b.key}`} className={item(inbox === b.key)} aria-current={inbox === b.key ? "page" : undefined}>
          <Dot tone={b.tone} />
          <span className="flex-1">{b.label}</span>
          <span className="num text-t3">{counts ? counts[b.key] : ""}</span>
        </Link>
      ))}
      <div className="t-label px-[9px] pb-[5px] pt-3.5">Designs</div>
      <div className="min-h-0 overflow-auto">
        {[...designs, ...(showExt ? external : [])].map((d) => (
          <Link key={d} to={`/?design=${encodeURIComponent(d)}`} aria-current={design === d ? "page" : undefined}
                className={`mono block truncate rounded-[6px] px-[9px] py-1 text-[12px] hover:no-underline ${design === d ? "bg-sel font-semibold text-t1" : "text-t2 hover:bg-fill"}`}>
            {d}
          </Link>
        ))}
        {external.length > 0 && (
          <button type="button" onClick={() => setShowExt((v) => !v)} aria-expanded={showExt}
                  className="block px-[9px] py-1 text-left text-[12px] text-t3 hover:text-t2">
            {showExt ? "Hide" : "Show"} {external.length} external (CirFix)
          </button>
        )}
      </div>
      <div className="t-label px-[9px] pb-[5px] pt-3.5">Insights</div>
      <Link to="/performance" className={item(loc.pathname.startsWith("/performance"))}>
        <BarChart3 size={15} strokeWidth={1.6} className="text-t2" aria-hidden="true" />Performance
      </Link>
      <Link to="/audit" className={item(loc.pathname === "/audit")}>
        <History size={15} strokeWidth={1.6} className="text-t2" aria-hidden="true" />Audit
      </Link>
      <div className="flex-1" />
      <div className="flex flex-col gap-[3px] border-t border-sep px-[9px] py-2 text-[11px] text-t3">
        <div className="flex items-center gap-1.5">
          <Dot tone={health?.docker ? "ok" : health?.docker === false ? "bad" : "muted"} size={6} />
          {health?.docker ? "Docker running" : health?.docker === false ? "Docker not running" : "Checking Docker…"}
        </div>
        {health && <div className="num">Spend ${health.spend_usd.toFixed(2)} of ${health.cap_usd.toFixed(2)} cap</div>}
      </div>
    </Pane>
  );
}
