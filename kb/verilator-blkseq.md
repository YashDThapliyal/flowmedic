# Verilator BLKSEQ and BLKANDNBLK

- `BLKSEQ`: a blocking assignment (`=`) inside an edge-triggered `always` block.
- `BLKANDNBLK`: the same variable receives both blocking and non-blocking assignments.

Rule of thumb: sequential (clocked) logic uses `<=`; combinational `always @(*)` logic uses `=`.

Why it matters: with `=`, later statements in the same block see the updated value immediately, so a register updated before another statement reads it no longer behaves like a flip-flop. Simulation results change, and simulation and synthesis may disagree.

Fix: use `<=` for every register assignment in clocked blocks.
