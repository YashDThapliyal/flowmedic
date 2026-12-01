# Verilator UNUSED and UNDRIVEN

- `UNUSEDSIGNAL` / `UNUSED`: a signal (or some of its bits) is declared but never read.
- `UNDRIVENSIGNAL` / `UNDRIVEN`: a signal is read but never assigned. It is X in simulation; synthesis may treat it as 0.

These are often symptoms. An unused helper signal next to a functional failure suggests that some expression which should read the helper was changed to read something else. Search for where the unused signal was meant to be used.

With `-Wall`, these warnings fail lint in this project.
