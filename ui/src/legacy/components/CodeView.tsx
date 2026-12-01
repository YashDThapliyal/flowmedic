// Read-only source and diff views (CodeMirror 6), anchored at a cited line.
import { useEffect, useRef } from "react";
import { EditorState, RangeSetBuilder, StateField } from "@codemirror/state";
import { Decoration, EditorView, lineNumbers, type DecorationSet } from "@codemirror/view";
import { StreamLanguage, syntaxHighlighting, HighlightStyle } from "@codemirror/language";
import { verilog } from "@codemirror/legacy-modes/mode/verilog";
import { unifiedMergeView } from "@codemirror/merge";
import { tags } from "@lezer/highlight";

const theme = EditorView.theme({
  "&": { fontSize: "12px", backgroundColor: "var(--bg)", color: "var(--label)", height: "100%" },
  ".cm-scroller": { fontFamily: "var(--font-mono)", lineHeight: "20px" },
  ".cm-gutters": { backgroundColor: "var(--bg)", color: "var(--label-2)", border: "none" },
  ".cm-activeLine, .cm-activeLineGutter": { backgroundColor: "transparent" },
  ".cm-cited": { backgroundColor: "var(--err-tint)" },
  "&.cm-focused": { outline: "none" },
  ".cm-changedLine": { backgroundColor: "var(--ok-tint) !important" },
  ".cm-deletedChunk": { backgroundColor: "var(--err-tint) !important" },
  ".cm-changedText": { background: "none !important" },
  ".cm-deletedText": { background: "none !important" },
});

const highlight = HighlightStyle.define([
  { tag: tags.keyword, color: "var(--accent)" },
  { tag: [tags.comment], color: "var(--label-2)", fontStyle: "italic" },
  { tag: [tags.number, tags.string], color: "var(--warn)" },
]);

function citedLine(line: number | undefined) {
  return StateField.define<DecorationSet>({
    create(state) {
      const b = new RangeSetBuilder<Decoration>();
      if (line && line >= 1 && line <= state.doc.lines) {
        const l = state.doc.line(line);
        b.add(l.from, l.from, Decoration.line({ class: "cm-cited" }));
      }
      return b.finish();
    },
    update: (d) => d,
    provide: (f) => EditorView.decorations.from(f),
  });
}

export function CodeView({ text, line, original, label }: { text: string; line?: number; original?: string; label: string }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!host.current) return;
    const extensions = [
      lineNumbers(), EditorState.readOnly.of(true), EditorView.editable.of(false), theme,
      StreamLanguage.define(verilog), syntaxHighlighting(highlight), citedLine(original === undefined ? line : undefined),
      EditorView.contentAttributes.of({ "aria-label": label, tabindex: "0" }),   // keyboard can scroll the code
    ];
    if (original !== undefined) extensions.push(unifiedMergeView({ original, mergeControls: false, gutter: true }));
    const view = new EditorView({ parent: host.current, state: EditorState.create({ doc: text, extensions }) });
    if (line && line <= view.state.doc.lines) {
      const pos = view.state.doc.line(line).from;
      view.dispatch({ effects: EditorView.scrollIntoView(pos, { y: "center" }) });
    }
    return () => view.destroy();
  }, [text, line, original, label]);
  return <div ref={host} className="h-full min-h-0 overflow-hidden" data-testid="code-view" />;
}
