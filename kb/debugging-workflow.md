# A debugging workflow for these designs

1. Read the failing checks. Lint and compile errors give an exact file:line - start there. Synthesis problems name the signal. Simulation failures name the test, signal, expected/got, and cycle.
2. Form one or two hypotheses, then read the RTL around the signal (its declaration, every assignment, every comparison that uses it).
3. Confirm with a cheap experiment: rerun only the failing test, lint one file, or grep for every driver of a signal.
4. When several checks fail, one root cause often explains all of them (a misspelled name breaks lint and the sim compile; a duplicate driver gives X in sim and a synth error).
5. Make the smallest fix, in rtl/ only, and rerun everything. If something still fails, there may be a second bug.
6. State your confidence honestly. "High" means the evidence pins the exact line.
