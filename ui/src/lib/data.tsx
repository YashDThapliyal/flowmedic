// App-wide data: the queue (one row per case) and server health (Docker, spend, cap, user).
// Polled: faster while a live run is investigating, slower otherwise.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, type Health, type QueueRow } from "./api";

type DataApi = {
  rows: QueueRow[] | null;          // null while the first load is in flight
  error: string;
  health: Health | null;
  refresh: () => void;
};

const Ctx = createContext<DataApi | null>(null);
const FAST_MS = 3000;
const SLOW_MS = 20000;
const HEALTH_MS = 15000;

export function DataProvider({ children }: { children: ReactNode }) {
  const [rows, setRows] = useState<QueueRow[] | null>(null);
  const [error, setError] = useState("");
  const [health, setHealth] = useState<Health | null>(null);
  const timer = useRef<number>();

  const loadQueue = useCallback(() => {
    window.clearTimeout(timer.current);
    api.queue()
      .then((d) => { setRows(d.rows); setError(""); return d.rows; })
      .catch((e: unknown) => { setError(e instanceof Error ? e.message : String(e)); return null; })
      .then((r) => {
        const busy = (r || []).some((x) => x.live_state === "investigating" || x.live_state === "awaiting_review");
        timer.current = window.setTimeout(loadQueue, busy ? FAST_MS : SLOW_MS);
      });
  }, []);

  useEffect(() => { loadQueue(); return () => window.clearTimeout(timer.current); }, [loadQueue]);
  useEffect(() => {
    const load = () => api.health().then(setHealth).catch(() => setHealth(null));
    load();
    const t = window.setInterval(load, HEALTH_MS);
    return () => window.clearInterval(t);
  }, []);

  const value = useMemo(() => ({ rows, error, health, refresh: loadQueue }), [rows, error, health, loadQueue]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useData(): DataApi {
  const v = useContext(Ctx);
  if (!v) throw new Error("useData outside DataProvider");
  return v;
}
