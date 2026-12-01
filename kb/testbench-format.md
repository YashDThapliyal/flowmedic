# This project's testbench output

Every testbench is self-checking and prints one line per test:
- `TEST <name> PASS`
- `TEST <name> FAIL: <signal> expected <x> got <y> at cycle <n>` (only the first mismatch per test)

Then a final line: `ALL TESTS PASSED`, or `TESTS FAILED: <k>` followed by `$fatal` (non-zero exit).

How to use it:
- Each test resets the design first, so tests are independent. Rerun one with the run_sim tool's `test` argument (it passes `+TEST=<name>`).
- `got x` means unknown: undriven, multiply driven, or uninitialized.
- The cycle number counts clock edges from the start of the simulation; small cycle numbers within a test usually point at reset or the first transition.
- The testbench is the specification. Never change it; change the RTL.
