// Source (DESIGN_SPEC "Source"): CodeMirror, read-only. Line numbers, the current line highlighted,
// evidence badges in a gutter column, and an inline annotation under the line linking to evidence.
import { useEffect, useRef } from "react";
import { EditorState, RangeSetBuilder, StateField, type Extension } from "@codemirror/state";
import { Decoration, EditorView, GutterMarker, gutter, lineNumbers, WidgetType, type DecorationSet } from "@codemirror/view";
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { verilog } from "@codemirror/legacy-modes/mode/verilog";
import { tags } from "@lezer/highlight";

export type LineBadge = { line: number; n: number; selected: boolean };
export type Annotation = { line: number; n: number; text: string };

const theme = EditorView.theme({
  "&": { fontSize: "13px", backgroundColor: "var(--fm-code)", color: "var(--fm-t1)", height: "100%" },
  ".cm-scroller": { fontFamily: "var(--font-mono)", lineHeight: "1.75" },
  ".cm-content": { padding: "8px 0" },
  ".cm-gutters": { backgroundColor: "var(--fm-code)", color: "var(--fm-gutter)", border: "none" },
  ".cm-lineNumbers .cm-gutterElement": { padding: "0 14px 0 6px", minWidth: "44px" },
  ".cm-fm-badges .cm-gutterElement": { width: "22px", display: "flex", alignItems: "center", justifyContent: "center" },
  ".cm-fm-current": { backgroundColor: "var(--fm-hl)" },
  ".cm-activeLine, .cm-activeLineGutter": { backgroundColor: "transparent" },
  "&.cm-focused": { outline: "none" },
});

const highlight = HighlightStyle.define([
  { tag: tags.keyword, color: "var(--fm-kw)" },
  { tag: [tags.number, tags.string], color: "var(--fm-num)" },
  { tag: tags.comment, color: "var(--fm-com)", fontStyle: "italic" },
  { tag: [tags.typeName, tags.meta], color: "var(--fm-typ)" },
]);

class BadgeMarker extends GutterMarker {
  constructor(readonly n: number, readonly selected: boolean) { super(); }
  eq(o: BadgeMarker) { return o.n === this.n && o.selected === this.selected; }
  toDOM() {
    const el = document.createElement("span");
    el.textContent = String(this.n);
    el.setAttribute("aria-label", `Evidence ${this.n}`);
    el.style.cssText = `display:inline-flex;align-items:center;justify-content:center;width:15px;height:15px;border-radius:50%;font:700 9px var(--font-sans);` +
      (this.selected ? "background:var(--fm-accStrong);color:var(--fm-accFg)" : "background:var(--fm-sigBg);color:var(--fm-sig)");
    return el;
  }
}

class NoteWidget extends WidgetType {
  constructor(readonly note: Annotation, readonly onClick?: (n: number) => void) { super(); }
  eq(o: NoteWidget) { return o.note.text === this.note.text && o.note.n === this.note.n; }
  toDOM() {
    const wrap = document.createElement("div");
    wrap.style.cssText = "padding:4px 0 6px 0";
    const box = document.createElement("button");
    box.type = "button";
    box.style.cssText = "display:inline-flex;gap:10px;align-items:baseline;max-width:720px;white-space:normal;text-align:left;background:var(--fm-sigBg);color:var(--fm-t1);" +
      "border-radius:7px;padding:7px 12px;font:13px/1.45 var(--font-sans);border:0;cursor:pointer";
    const n = document.createElement("b");
    n.textContent = String(this.note.n);
    n.style.cssText = "color:var(--fm-sig);font-size:11px";
    const t = document.createElement("span");
    t.textContent = this.note.text;
    box.append(n, t);
    box.onclick = () => this.onClick?.(this.note.n);
    wrap.append(box);
    return wrap;
  }
}

function decorations(current: number | null, notes: Annotation[], onNote?: (n: number) => void): Extension {
  return StateField.define<DecorationSet>({
    create(state) {
      const marks: { from: number; deco: Decoration }[] = [];
      if (current && current >= 1 && current <= state.doc.lines) {
        marks.push({ from: state.doc.line(current).from, deco: Decoration.line({ class: "cm-fm-current" }) });
      }
      for (const note of notes) {
        if (note.line < 1 || note.line > state.doc.lines) continue;
        marks.push({ from: state.doc.line(note.line).to, deco: Decoration.widget({ widget: new NoteWidget(note, onNote), block: true, side: 1 }) });
      }
      marks.sort((a, b) => a.from - b.from);
      const b = new RangeSetBuilder<Decoration>();
      for (const m of marks) b.add(m.from, m.from, m.deco);
      return b.finish();
    },
    update: (d) => d,
    provide: (f) => EditorView.decorations.from(f),
  });
}

export function SourceView({ text, line, badges, notes, onNote }:
  { text: string; line: number | null; badges: LineBadge[]; notes: Annotation[]; onNote?: (n: number) => void }) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  useEffect(() => {
    if (!host.current) return;
    const byLine = new Map(badges.map((b) => [b.line, b]));
    const badgeGutter = gutter({
      class: "cm-fm-badges",
      lineMarker: (v, blk) => {
        const ln = v.state.doc.lineAt(blk.from).number;
        const b = byLine.get(ln);
        return b ? new BadgeMarker(b.n, b.selected) : null;
      },
    });
    const state = EditorState.create({
      doc: text,
      extensions: [badgeGutter, lineNumbers(), EditorState.readOnly.of(true), EditorView.editable.of(false), StreamLanguage.define(verilog),
        syntaxHighlighting(highlight), theme, decorations(line, notes, onNote), EditorView.contentAttributes.of({ "aria-label": "Source code" })],
    });
    view.current?.destroy();
    view.current = new EditorView({ state, parent: host.current });
    if (line && line <= state.doc.lines) {
      const pos = state.doc.line(line).from;
      view.current.dispatch({ effects: EditorView.scrollIntoView(pos, { y: "start", yMargin: 120 }) });
    }
    return () => { view.current?.destroy(); view.current = null; };
  }, [text, line, JSON.stringify(badges), JSON.stringify(notes)]); // eslint-disable-line react-hooks/exhaustive-deps
  return <div ref={host} className="h-full min-h-0 overflow-hidden" aria-label="Source" />;
}
