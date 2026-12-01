# Verilator MULTIDRIVEN

`%Warning-MULTIDRIVEN`: a variable is assigned from more than one `always` block.

In hardware a net or register can have only one driver. Keep every assignment to a register (including its reset) in a single `always` block.

Note: Verilator does not report every multiple-driver situation (for example two continuous assignments to one wire). Yosys's `check` pass is stricter; see yosys-multiple-drivers.md.
