# Reading Icarus Verilog (iverilog / vvp) errors

Compile errors (from `iverilog`):
- `syntax error` with a file:line: usually a missing `end`, `endcase`, semicolon, or parenthesis. The reported line is often after the real problem; look a few lines above, and at the begin/end pairing of the enclosing block.
- `Unable to bind wire/reg/memory 'x'`: undeclared or misspelled name.
- `I give up.` follows earlier errors; read the first error, not the last.

Run-time output (from `vvp`):
- This project's testbenches print `TEST <name> FAIL: ...` lines and end with `$fatal` on failure (see testbench-format.md).
- `X` (unknown) values in a FAIL line mean something is undriven, driven twice with different values, or not reset.

If the testbench never finishes, the watchdog prints a `timeout` failure. A combinational loop can also hang the simulator at one time step.
