// App frame: a sticky toolbar (the only blurred surface besides popovers), navigation, settings,
// and the ⌘K command palette.
import { useEffect, useState, type ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { Command } from "cmdk";
import { Moon, Search, Sun, Monitor, Focus } from "lucide-react";
import { api, type QueueRow } from "../lib/api";
import { useSetting, type AvatarMode, type Theme } from "../lib/settings";

export function Shell({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useSetting<Theme>("fm.theme", "system");
  const [avatar, setAvatar] = useSetting<AvatarMode>("fm.avatar", "on");
  const [palette, setPalette] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((p) => !p); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const next: Record<Theme, Theme> = { system: "light", light: "dark", dark: "system" };
  const ThemeIcon = theme === "dark" ? Moon : theme === "light" ? Sun : Monitor;
  const link = ({ isActive }: { isActive: boolean }) =>
    `h-7 inline-flex items-center rounded-[6px] px-2.5 ${isActive ? "bg-fill text-label font-semibold" : "text-label-2 hover:text-label"}`;
  return (
    <div className="flex h-full flex-col" data-avatar={avatar}>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-bg focus:p-2">
        Skip to content</a>
      <header className="sticky top-0 z-30 flex h-12 shrink-0 items-center gap-2 border-b border-sep px-4 backdrop-blur-md"
              style={{ background: "var(--toolbar)" }}>
        <span className="t-headline mr-3">FlowMedic</span>
        <nav aria-label="Main" className="flex items-center gap-1">
          <NavLink to="/" end className={link}>Queue</NavLink>
          <NavLink to="/bins" className={link}>Bins</NavLink>
          <NavLink to="/results" className={link}>Results</NavLink>
          <NavLink to="/system" className={link}>System map</NavLink>
          <NavLink to="/audit" className={link}>Audit</NavLink>
        </nav>
        <div className="flex-1" />
        <button type="button" onClick={() => setPalette(true)}
                className="inline-flex h-7 items-center gap-2 rounded-[6px] border border-sep px-2.5 text-label-2 hover:text-label">
          <Search size={14} aria-hidden="true" /> Search <span className="t-caption mono">⌘K</span>
        </button>
        <button type="button" aria-label={`Theme: ${theme}. Switch to ${next[theme]}`} title={`Theme: ${theme}`}
                onClick={() => setTheme(next[theme])}
                className="inline-flex size-7 items-center justify-center rounded-[6px] text-label-2 hover:bg-bg-2 hover:text-label">
          <ThemeIcon size={20} strokeWidth={1.5} aria-hidden="true" />
        </button>
        <button type="button" aria-pressed={avatar === "focus"} onClick={() => setAvatar(avatar === "focus" ? "on" : "focus")}
                title="Focus mode replaces Pip with a plain status dot"
                className={`inline-flex h-7 items-center gap-1.5 rounded-[6px] px-2.5 hover:bg-bg-2 ${avatar === "focus" ? "bg-fill font-semibold text-label" : "text-label-2 hover:text-label"}`}>
          <Focus size={20} strokeWidth={1.5} aria-hidden="true" /> Focus mode
        </button>
      </header>
      <main id="main" className="min-h-0 flex-1">{children}</main>
      {palette && <Palette onClose={() => setPalette(false)} />}
    </div>
  );
}

function Palette({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const [rows, setRows] = useState<QueueRow[]>([]);
  useEffect(() => { api.queue().then((d) => setRows(d.rows)).catch(() => setRows([])); }, []);
  const go = (to: string) => { onClose(); navigate(to); };
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/20 pt-[12vh]" onClick={onClose}>
      <div onClick={(e) => e.stopPropagation()} className="w-[560px] max-w-[92vw] overflow-hidden rounded-[12px] border border-sep bg-bg"
           style={{ boxShadow: "var(--shadow-float)" }}>
        <Command label="Command palette" loop onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}>
          <Command.Input autoFocus placeholder="Go to a case, a page, or a command" aria-label="Command"
                         className="h-11 w-full border-b border-sep bg-transparent px-4 text-[14px] outline-none" />
          <Command.List className="max-h-[360px] overflow-auto p-1.5">
            <Command.Empty className="p-4 text-label-2">No match.</Command.Empty>
            <Command.Group heading="Pages" className="t-eyebrow px-2 py-1">
              <Item onSelect={() => go("/")}>Queue</Item>
              <Item onSelect={() => go("/results")}>Results</Item>
              <Item onSelect={() => go("/system")}>System map</Item>
              <Item onSelect={() => go("/bins")}>Signature bins</Item>
              <Item onSelect={() => go("/audit")}>Audit</Item>
              <Item onSelect={() => { onClose(); if ("Notification" in window) Notification.requestPermission().then((p) => {
                localStorage.setItem("fm.osnotify", p === "granted" ? "on" : "off"); }); }}>Enable OS notifications (needs you, verify done)</Item>
            </Command.Group>
            <Command.Group heading="Cases" className="t-eyebrow px-2 py-1">
              {rows.slice(0, 400).map((r) => (
                <Item key={r.case_id} value={`${r.case_id} ${r.design} ${r.tier}`} onSelect={() => go(`/run/${r.run_id}`)}>
                  <span className="mono">{r.case_id}</span>
                  <span className="text-label-2">{r.design} · {r.tier}</span>
                </Item>
              ))}
            </Command.Group>
          </Command.List>
        </Command>
      </div>
    </div>
  );
}

function Item({ children, onSelect, value }: { children: ReactNode; onSelect: () => void; value?: string }) {
  return (
    <Command.Item value={value} onSelect={onSelect}
                  className="flex h-8 cursor-pointer items-center justify-between gap-3 rounded-[6px] px-2.5 text-[13px] font-normal text-label data-[selected=true]:bg-accent-tint">
      {children}
    </Command.Item>
  );
}
