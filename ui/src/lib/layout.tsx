// Which side panels are showing. Each place (the inbox, a case, Performance) has its own defaults
// and remembers the user's toggles. Layout changes never touch the selection (lib/selection.tsx),
// so hiding or showing a panel keeps the case, evidence, signal, cycle and line.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

export type Place = "home" | "case" | "perf";
export type PanelState = { sidebar: boolean; queue: boolean; inspector: boolean; focus: boolean };

const DEFAULTS: Record<Place, PanelState> = {
  home: { sidebar: true, queue: true, inspector: false, focus: false },
  case: { sidebar: false, queue: true, inspector: true, focus: false },
  perf: { sidebar: true, queue: false, inspector: false, focus: false },
};

function load(place: Place): PanelState {
  try {
    const raw = localStorage.getItem(`fm.layout.${place}`);
    return raw ? { ...DEFAULTS[place], ...JSON.parse(raw), focus: false } : DEFAULTS[place];
  } catch {
    return DEFAULTS[place];
  }
}

type LayoutApi = {
  place: Place;
  panels: PanelState;
  setPlace: (p: Place) => void;
  toggle: (k: keyof PanelState) => void;
  set: (patch: Partial<PanelState>) => void;
};

const Ctx = createContext<LayoutApi | null>(null);

export function LayoutProvider({ children }: { children: ReactNode }) {
  const [place, setPlaceState] = useState<Place>("home");
  const [all, setAll] = useState<Record<Place, PanelState>>(() => ({ home: load("home"), case: load("case"), perf: load("perf") }));
  const panels = all[place];

  useEffect(() => {
    try { localStorage.setItem(`fm.layout.${place}`, JSON.stringify({ ...all[place], focus: false })); } catch { /* ignore */ }
  }, [all, place]);

  const set = useCallback((patch: Partial<PanelState>) =>
    setAll((prev) => ({ ...prev, [place]: { ...prev[place], ...patch } })), [place]);
  const toggle = useCallback((k: keyof PanelState) =>
    setAll((prev) => ({ ...prev, [place]: { ...prev[place], [k]: !prev[place][k] } })), [place]);
  const setPlace = useCallback((p: Place) => setPlaceState(p), []);

  const api = useMemo(() => ({ place, panels, setPlace, toggle, set }), [place, panels, setPlace, toggle, set]);
  return <Ctx.Provider value={api}>{children}</Ctx.Provider>;
}

export function useLayout(): LayoutApi {
  const v = useContext(Ctx);
  if (!v) throw new Error("useLayout outside LayoutProvider");
  return v;
}

/** Pages call this to say where they are, so the shell applies that place's panel defaults. */
export function usePlace(p: Place): void {
  const { setPlace } = useLayout();
  useEffect(() => setPlace(p), [p, setPlace]);
}
