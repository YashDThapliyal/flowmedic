# Yosys: combinational loops

Signs: `found logic loop` / combinational loop warnings from `check`, and a failing `check -assert`.

Meaning: a signal depends on itself through combinational logic only, with no register in the path. In hardware this oscillates or settles unpredictably; in simulation it may show X or stall.

Finding it: look for a signal that appears, directly or through intermediate wires, in its own right-hand side. A common cause is an operand replaced by the output by mistake. Follow the expression's inputs until you return to the starting signal, then restore the intended input.
