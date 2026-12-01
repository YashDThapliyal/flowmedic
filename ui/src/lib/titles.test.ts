import { describe, expect, it } from "vitest";
import { diffStat, groupLabel, repairTitle } from "./titles";

describe("groupLabel", () => {
  it("names a test mismatch by test and signal", () => {
    expect(groupLabel("sim failed: N of N tests failed. | TEST muldiv FAIL: out_data expected N got N at cycle N"))
      .toBe("muldiv · out_data mismatch");
  });
  it("names lint warnings by their code", () => {
    expect(groupLabel("lint: %Warning-WIDTHEXPAND: _ Operator NEQ expects N bits")).toBe("Lint · WIDTHEXPAND");
    expect(groupLabel("lint: %Error: _ Define or directive not defined: _ | %Error: Exiting")).toBe("Lint error · Define or directive not defined:");
  });
  it("handles synthesis and empty signatures", () => {
    expect(groupLabel("synth: Yosys failed (exit N) | _ ERROR: Unimplemented compiler directive")).toBe("Synthesis · Unimplemented compiler directive");
    expect(groupLabel("")).toBe("No failure");
  });
});

describe("repairTitle", () => {
  const diff = "--- a/rtl/picorv32.v\n+++ b/rtl/picorv32.v\n@@ -1,2 +1,2 @@\n-a\n-b\n+c\n+d\n";
  it("counts lines and names files", () => {
    expect(diffStat(diff)).toEqual({ added: 2, removed: 2, files: ["rtl/picorv32.v"] });
    expect(repairTitle(diff)).toBe("+2 −2 in picorv32.v");
    expect(repairTitle("")).toBe("No repair proposed");
  });
});
