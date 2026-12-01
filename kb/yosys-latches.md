# Yosys: inferred latches

Signs in the log:
- `Latch inferred for signal \module.\sig from process ...` (from `proc_dlatch`)
- `$dlatch` / `$_DLATCH_*` cells in the `stat` cell list

(`No latch inferred for signal ...` lines are normal.)

Meaning: in a combinational block, some path leaves a signal unassigned, so the hardware must remember its old value. In synchronous designs this is almost always a bug.

Finding it: take the signal name from the message and open the combinational block that assigns it. Look for a path through `if`/`case` that never assigns it: a missing `else`, a `case` without `default`, or no default assignment at the top of the block. Assigning a default at the top of the block is the usual fix.
