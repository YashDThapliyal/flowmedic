# Blocking vs non-blocking assignments

- Non-blocking `<=`: every right-hand side is evaluated at the clock edge, then all registers update together. Use in clocked blocks.
- Blocking `=`: runs in order like software, so later statements see new values. Use in combinational blocks.

General failure pattern: in a clocked block, a register is updated with `=` and then read by a later statement in the same block. The later statement uses the *new* value, so data appears one step early: an index advances before it is used, or a shift happens twice.

Verilator reports these as BLKSEQ. The fix is to change the clocked assignment to `<=`.
