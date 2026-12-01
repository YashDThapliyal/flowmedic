import { describe, expect, it } from "vitest";
import { parseDiff, sideBySide } from "./diff";

const DIFF = `--- a/rtl/picorv32.v
+++ b/rtl/picorv32.v
@@ -2229,4 +2229,4 @@ module picorv32_pcpi_mul
 \t\t\t3'b001: instr_mulh <= 1;
-\t\t\t3'b010: instr_mulhu <= 1;
-\t\t\t3'b011: instr_mulhsu <= 1;
+\t\t\t3'b010: instr_mulhsu <= 1;
+\t\t\t3'b011: instr_mulhu <= 1;
 \t\tendcase
`;

describe("parseDiff", () => {
  it("numbers old and new lines and counts changes", () => {
    const [f] = parseDiff(DIFF);
    expect(f.path).toBe("rtl/picorv32.v");
    expect([f.added, f.removed]).toEqual([2, 2]);
    const rows = f.hunks[0].rows;
    expect(rows.map((r) => r.kind)).toEqual(["ctx", "del", "del", "add", "add", "ctx"]);
    expect(rows[1]).toMatchObject({ old: 2230, new: null });
    expect(rows[3]).toMatchObject({ old: null, new: 2230 });
    expect(rows[5]).toMatchObject({ old: 2232, new: 2232 });
    expect(f.hunks[0].section).toBe("module picorv32_pcpi_mul");
  });
  it("pairs deletions with additions side by side", () => {
    const pairs = sideBySide(parseDiff(DIFF)[0].hunks[0].rows);
    expect(pairs).toHaveLength(4);
    expect(pairs[1].left?.kind).toBe("del");
    expect(pairs[1].right?.kind).toBe("add");
  });
});
