// Pages tell the toolbar what to show: title, subtitle, and whether there is a Back button.
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type ToolbarInfo = { title: string; subtitle?: string; back?: boolean };
const Ctx = createContext<{ info: ToolbarInfo; set: (i: ToolbarInfo) => void } | null>(null);

export function ToolbarProvider({ children }: { children: ReactNode }) {
  const [info, set] = useState<ToolbarInfo>({ title: "" });
  return <Ctx.Provider value={{ info, set }}>{children}</Ctx.Provider>;
}

export function useToolbarInfo(): ToolbarInfo {
  return useContext(Ctx)?.info || { title: "" };
}

export function useToolbar(title: string, subtitle = "", back = false): void {
  const ctx = useContext(Ctx);
  useEffect(() => { ctx?.set({ title, subtitle, back }); }, [ctx?.set, title, subtitle, back]); // eslint-disable-line react-hooks/exhaustive-deps
}
