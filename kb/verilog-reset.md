# Reset bugs

Typical problems:
- A register resets to the wrong value. This is sometimes visible only later, for example when a counter that starts at the wrong value makes the first interval after reset a different length from the rest.
- An inverted reset condition, so the design is held in reset when it should run.
- A register missing from the reset branch, so it starts as X in simulation.
- Reset logic split into a separate always block, which creates two drivers.

Debugging: if failures appear right after reset, or only in the first interval after reset, read the reset branch of every clocked block first.
