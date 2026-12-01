// In-app notifications, only for "needs you" and "verify done" (13B). Optional OS notifications
// when the engineer has turned them on (command palette) and the browser allows them.
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { X } from "lucide-react";

type Toast = { id: number; title: string; body?: string };
const Ctx = createContext<(t: Omit<Toast, "id">) => void>(() => {});
export const useToast = () => useContext(Ctx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((t: Omit<Toast, "id">) => {
    const id = Date.now() + Math.random();
    setToasts((all) => [...all.slice(-2), { ...t, id }]);
    setTimeout(() => setToasts((all) => all.filter((x) => x.id !== id)), 6000);
    try {
      if (localStorage.getItem("fm.osnotify") === "on" && "Notification" in window && Notification.permission === "granted" && document.hidden) {
        new Notification(t.title, { body: t.body });
      }
    } catch { /* notifications unavailable */ }
  }, []);
  return (
    <Ctx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed right-4 top-14 z-50 flex w-80 flex-col gap-2" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} data-testid="toast" className="pointer-events-auto flex items-start gap-3 rounded-[10px] border border-sep bg-bg px-4 py-3"
               style={{ boxShadow: "var(--shadow-float)" }}>
            <div className="flex min-w-0 flex-1 flex-col gap-0.5">
              <span className="font-semibold">{t.title}</span>
              {t.body && <span className="t-caption text-label-2">{t.body}</span>}
            </div>
            <button type="button" aria-label="Dismiss" onClick={() => setToasts((all) => all.filter((x) => x.id !== t.id))}
                    className="text-label-2 hover:text-label"><X size={16} aria-hidden="true" /></button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}
