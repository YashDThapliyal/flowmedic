// The one main window: toolbar (50px) over navigator | page. Pages lay out their own queue,
// workspace and inspector. Shortcuts: ⌘0 navigator, ⌥⌘0 inspector, ⌃⌘F focus layout, ⌘K search.
import { useEffect, useState, type ReactNode } from "react";
import { ChevronLeft, PanelLeft, PanelRight, Search } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useLayout } from "../lib/layout";
import { useToolbarInfo } from "../lib/toolbar";
import { IconButton, Kbd } from "../ui/kit";
import { Navigator } from "./Navigator";
import { CommandSearch } from "./CommandSearch";

export function AppShell({ children }: { children: ReactNode }) {
  const { panels, toggle, place } = useLayout();
  const info = useToolbarInfo();
  const navigate = useNavigate();
  const [search, setSearch] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.closest?.("input, textarea, [contenteditable=true]");
      if (e.metaKey && !e.ctrlKey && e.key.toLowerCase() === "k") { e.preventDefault(); setSearch((s) => !s); return; }
      if (typing) return;
      if (e.metaKey && !e.altKey && e.code === "Digit0") { e.preventDefault(); toggle("sidebar"); }
      else if (e.metaKey && e.altKey && e.code === "Digit0") { e.preventDefault(); toggle("inspector"); }
      else if (e.metaKey && e.ctrlKey && e.code === "KeyF" && place === "case") { e.preventDefault(); toggle("focus"); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle, place]);

  return (
    <div className="flex h-full flex-col bg-win text-t1">
      <a href="#workspace" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-win focus:p-2">Skip to content</a>
      <header className="flex h-[50px] shrink-0 items-center gap-1.5 border-b border-sep bg-chrome px-3">
        <IconButton label={`${panels.sidebar ? "Hide" : "Show"} navigator (⌘0)`} pressed={panels.sidebar} onClick={() => toggle("sidebar")}>
          <PanelLeft size={16} strokeWidth={1.6} aria-hidden="true" />
        </IconButton>
        {info.back && (
          <IconButton label="Back" onClick={() => navigate(-1)}><ChevronLeft size={18} strokeWidth={1.8} aria-hidden="true" /></IconButton>
        )}
        <div className="ml-1.5 flex min-w-0 items-baseline gap-2">
          <h1 className="truncate text-[13px] font-semibold">{info.title}</h1>
          {info.subtitle && <span className="truncate text-[12px] text-t3">{info.subtitle}</span>}
        </div>
        <div className="flex-1" />
        <button type="button" onClick={() => setSearch(true)}
                className="flex h-7 w-[220px] items-center gap-1.5 rounded-[7px] bg-fill px-2.5 text-[13px] text-t2 hover:bg-fill2">
          <Search size={14} strokeWidth={1.8} aria-hidden="true" />
          <span className="flex-1 text-left">Go to case, signal, file</span>
          <Kbd>⌘K</Kbd>
        </button>
        {place === "case" && (
          <IconButton label={`${panels.inspector ? "Hide" : "Show"} review inspector (⌥⌘0)`} pressed={panels.inspector} onClick={() => toggle("inspector")}>
            <PanelRight size={16} strokeWidth={1.6} aria-hidden="true" />
          </IconButton>
        )}
      </header>
      <div className="flex min-h-0 flex-1">
        {panels.sidebar && !panels.focus && <Navigator />}
        <div id="workspace" className="flex min-w-0 flex-1">{children}</div>
      </div>
      {search && <CommandSearch onClose={() => setSearch(false)} />}
    </div>
  );
}
