# Verilator CASEINCOMPLETE, LATCH, COMBDLY

- `CASEINCOMPLETE`: a `case` statement does not cover every value and has no `default`. In a combinational block that can create a latch.
- `LATCH`: a combinational block does not assign a signal on every path.
- `COMBDLY`: a non-blocking `<=` was used in a combinational block; use `=` there.

Verilator only reports some latch problems (especially for plain `always @(*)` blocks). Yosys is the definitive check in this project: if synthesis reports an inferred latch, look for a combinational block where a signal is not assigned on every path (see verilog-latches.md).
