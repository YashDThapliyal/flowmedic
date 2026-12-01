// The first wrong value: the cycle where the failing signal first took the value the test saw.
// Testbenches often capture outputs and check them later, so this re-simulates backwards (Docker).
import { useEffect, useState } from "react";
import { api, type InvestigationPath } from "./api";

export type OriginState = { status: "idle" | "loading" | "found" | "missing" | "unavailable"; cycle?: number; reason?: string };
const cache = new Map<string, OriginState>();

export function useOrigin(runId: string, div: InvestigationPath["divergence"] | undefined, dockerUp: boolean | null): [OriginState, () => void] {
  const key = div ? `${runId}|${div.signal}|${div.observed}|${div.checked_at}` : "";
  const [state, setState] = useState<OriginState>(() => (key && cache.get(key)) || { status: "idle" });
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    if (!div || !key) { setState({ status: "idle" }); return; }
    const hit = cache.get(key);
    if (hit && hit.status !== "unavailable") { setState(hit); return; }
    if (dockerUp === false) { setState({ status: "unavailable", reason: "Docker is not running" }); return; }
    let live = true;
    setState({ status: "loading" });
    api.origin(runId, div.signal, div.observed, div.checked_at)
      .then((o) => {
        const s: OriginState = o.found ? { status: "found", cycle: o.cycle } : { status: "missing", reason: o.reason };
        cache.set(key, s);
        if (live) setState(s);
      })
      .catch((e: unknown) => { if (live) setState({ status: "unavailable", reason: e instanceof Error ? e.message : String(e) }); });
    return () => { live = false; };
  }, [key, runId, dockerUp, nonce]); // eslint-disable-line react-hooks/exhaustive-deps
  return [state, () => { cache.delete(key); setNonce((n) => n + 1); }];
}
