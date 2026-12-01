// Deterministic short labels the API has no field for (the agreed fallback rules; no model call).

/** A failure-signature group name, e.g. "muldiv · out_data mismatch" or "Lint · WIDTHEXPAND". */
export function groupLabel(signature: string): string {
  const sig = (signature || "").trim();
  if (!sig || sig === "(no failure)") return "No failure";
  const test = sig.match(/TEST (\w+) FAIL: ([\w.[\]]+) expected/);
  if (test) return `${test[1]} · ${test[2]} mismatch`;
  const anyTest = sig.match(/TEST (\w+) FAIL:?\s*(.*)$/);
  if (anyTest) return `${anyTest[1]} · ${clipWords(anyTest[2].replace(/[_|]/g, " "), 5) || "fails"}`;
  const warn = sig.match(/%(Warning|Error)-([A-Z0-9_]+)/);
  if (warn) return `Lint · ${warn[2]}`;
  const err = sig.match(/%Error:\s*_?\s*([^|%]+)/);
  if (err) return `Lint error · ${clipWords(err[1], 6)}`;
  const synth = sig.match(/ERROR:\s*([^|]+)/);
  if (synth) return `Synthesis · ${clipWords(synth[1], 6)}`;
  if (/flow config/.test(sig)) return `Flow config · ${clipWords(sig.replace(/^.*flow config:\s*/, ""), 6)}`;
  return clipWords(sig.replace(/^(\w+) failed:\s*/, "$1: ").replace(/N of N tests failed\.\s*\|?\s*/, ""), 7);
}

export function clipWords(text: string, n: number): string {
  const words = text.replace(/\s+/g, " ").trim().split(" ").filter((w) => w && w !== "_");
  return words.length > n ? `${words.slice(0, n).join(" ")}…` : words.join(" ");
}

/** "Simulation failure" etc. from the queue's stage. */
export function failureKind(stage: string): string {
  return ({ sim: "Simulation failure", lint: "Lint failure", synth: "Synthesis failure", flow: "Flow configuration failure" } as Record<string, string>)[stage]
    || "Failure";
}

/** "+2 −2 in picorv32.v" from a unified diff. */
export function diffStat(diff: string | undefined): { added: number; removed: number; files: string[] } {
  const text = diff || "";
  const files = [...text.matchAll(/^\+\+\+ b\/(\S+)/gm)].map((m) => m[1]);
  const added = (text.match(/^\+(?!\+\+)/gm) || []).length;
  const removed = (text.match(/^-(?!--)/gm) || []).length;
  return { added, removed, files };
}

export function repairTitle(diff: string | undefined): string {
  const { added, removed, files } = diffStat(diff);
  if (!files.length) return "No repair proposed";
  const base = files.map((f) => f.split("/").pop()).join(", ");
  return `+${added} −${removed} in ${base}`;
}
