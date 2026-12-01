import { describe, expect, it } from "vitest";
import { applyPatch, evidencePatch, parseSelection } from "./selection";
import type { EvidenceItem } from "./api";

describe("selection model", () => {
  it("round-trips through the URL and drops defaults", () => {
    const p = applyPatch(new URLSearchParams("tab=evidence"), { tab: "waveform", sig: "out_data", cyc: 2496, rev: "base" });
    expect(p.toString()).toBe("tab=waveform&sig=out_data&cyc=2496");
    expect(parseSelection(p)).toMatchObject({ tab: "waveform", sig: "out_data", cyc: 2496, rev: "base", ev: null });
  });
  it("a divergence item selects its signal at the traced first wrong cycle", () => {
    const item: EvidenceItem = { n: 2, kind: "waveform", text: "", signal: "out_data", checked_at: 5700, divergence: true };
    expect(evidencePatch(item, 2496)).toEqual({ ev: 2, sig: "out_data", cyc: 2496 });
    expect(evidencePatch(item, null)).toEqual({ ev: 2, sig: "out_data", cyc: 5700 });
  });
  it("a source item keeps the cycle (it does not name one) and sets file:line", () => {
    const start = applyPatch(new URLSearchParams(), { sig: "out_data", cyc: 2496 });
    const next = applyPatch(start, evidencePatch({ n: 3, kind: "source", text: "", file: "rtl/picorv32.v", line: 2231 }));
    expect(parseSelection(next)).toMatchObject({ ev: 3, sig: "out_data", cyc: 2496, file: "rtl/picorv32.v", line: 2231 });
  });
});
