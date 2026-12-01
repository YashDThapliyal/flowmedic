# Verilator: undeclared or misspelled names

Message forms:
- `%Error: ... Can't find definition of variable: '<name>'`
- `%Warning-IMPLICIT: ... Signal definition not found, creating implicitly`

Meaning: a name is used that was never declared. Usually a typo, or a signal renamed in some places but not others.

How to debug:
- The message gives the file and line of the bad use. Compare the name against the declared signals; a near-identical declared name is the likely intent.
- Icarus reports the same problem at compile time ("Unable to bind ..."), so simulation fails too. One fix clears both.
- An implicit net (a typo on the left side of a continuous assignment or in a port connection) silently becomes a 1-bit wire, which can surface later as width warnings or X values.
