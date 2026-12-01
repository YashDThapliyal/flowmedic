// The open case registers its files and signals here so ⌘K can jump to them.
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type CaseIndex = {
  caseId: string;
  files: string[];
  signals: { name: string; module: string }[];
  openFile: (path: string) => void;
  openSignal: (name: string) => void;
};

const Ctx = createContext<{ index: CaseIndex | null; set: (i: CaseIndex | null) => void } | null>(null);

export function CaseIndexProvider({ children }: { children: ReactNode }) {
  const [index, set] = useState<CaseIndex | null>(null);
  return <Ctx.Provider value={{ index, set }}>{children}</Ctx.Provider>;
}

export function useCaseIndex(): CaseIndex | null {
  return useContext(Ctx)?.index || null;
}

export function useRegisterCaseIndex(index: CaseIndex | null): void {
  const ctx = useContext(Ctx);
  useEffect(() => {
    ctx?.set(index);
    return () => ctx?.set(null);
  }, [index]); // eslint-disable-line react-hooks/exhaustive-deps
}
