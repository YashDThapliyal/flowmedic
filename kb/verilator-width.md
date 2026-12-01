# Verilator WIDTH warnings (WIDTHEXPAND, WIDTHTRUNC)

Verilator compares the bit width of both sides of an assignment and of operator inputs.

- `WIDTHTRUNC`: a wider value goes into a narrower target, so high bits are dropped.
- `WIDTHEXPAND`: a narrower value is used where a wider one is expected and is zero-extended.

Typical causes:
- A declaration's range is wrong, so every use of that signal mismatches. Several warnings on different lines that all involve the same signal usually mean the declaration is wrong, not the uses.
- A sized constant has the wrong size for what it is compared with.
- Arithmetic results are one bit wider than the target; slice explicitly if that is intended.

Fix the declaration or the constant so the widths agree. Silencing the warning with a pragma hides the problem.
