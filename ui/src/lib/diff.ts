// Parse a unified diff into files → hunks → rows with old and new line numbers.

export type DiffRow = { kind: "ctx" | "del" | "add"; old: number | null; new: number | null; text: string };
export type Hunk = { oldStart: number; oldLen: number; newStart: number; newLen: number; section: string; rows: DiffRow[] };
export type DiffFile = { path: string; hunks: Hunk[]; added: number; removed: number };

export function parseDiff(diff: string): DiffFile[] {
  const files: DiffFile[] = [];
  let file: DiffFile | null = null;
  let hunk: Hunk | null = null;
  let o = 0;
  let n = 0;
  for (const line of (diff || "").split("\n")) {
    if (line.startsWith("+++ ")) {
      file = { path: line.slice(4).replace(/^b\//, ""), hunks: [], added: 0, removed: 0 };
      files.push(file);
      hunk = null;
      continue;
    }
    if (line.startsWith("--- ") || line.startsWith("diff ") || line.startsWith("index ")) continue;
    const h = line.match(/^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@\s?(.*)$/);
    if (h && file) {
      hunk = { oldStart: +h[1], oldLen: h[2] === undefined ? 1 : +h[2], newStart: +h[3], newLen: h[4] === undefined ? 1 : +h[4], section: h[5] || "", rows: [] };
      file.hunks.push(hunk);
      o = hunk.oldStart;
      n = hunk.newStart;
      continue;
    }
    if (!hunk || !file) continue;
    if (line.startsWith("-")) { hunk.rows.push({ kind: "del", old: o++, new: null, text: line.slice(1) }); file.removed++; }
    else if (line.startsWith("+")) { hunk.rows.push({ kind: "add", old: null, new: n++, text: line.slice(1) }); file.added++; }
    else if (line.startsWith(" ") || line === "") {
      if (line === "" && hunk.rows.length && o >= hunk.oldStart + hunk.oldLen) continue;   // trailing newline
      hunk.rows.push({ kind: "ctx", old: o++, new: n++, text: line.slice(1) });
    }
  }
  return files;
}

/** Pair deleted and added rows for the side-by-side view. */
export function sideBySide(rows: DiffRow[]): { left: DiffRow | null; right: DiffRow | null }[] {
  const out: { left: DiffRow | null; right: DiffRow | null }[] = [];
  let i = 0;
  while (i < rows.length) {
    if (rows[i].kind === "ctx") { out.push({ left: rows[i], right: rows[i] }); i++; continue; }
    const dels: DiffRow[] = [];
    const adds: DiffRow[] = [];
    while (i < rows.length && rows[i].kind === "del") dels.push(rows[i++]);
    while (i < rows.length && rows[i].kind === "add") adds.push(rows[i++]);
    for (let k = 0; k < Math.max(dels.length, adds.length); k++) out.push({ left: dels[k] || null, right: adds[k] || null });
  }
  return out;
}
