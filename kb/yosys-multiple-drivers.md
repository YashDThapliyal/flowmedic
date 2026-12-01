# Yosys: multiple drivers

Signs in the log:
- `Warning: multiple conflicting drivers for module.\sig`
- `Warning: Drivers conflicting with a constant ... driver`
- `ERROR: Found N problems in 'check -assert'`

Meaning: two sources drive the same net, for example two continuous assignments to one wire, or one register assigned from two always blocks. It is a structural error even when both sources happen to compute the same value.

Simulators can be lenient here (equal values resolve quietly), and lint does not catch every form, so synthesis may be the only failing check.

Fix: list every driver of the signal (search for continuous assignments to it and for procedural assignments to it), keep the intended one, and remove the rest.
