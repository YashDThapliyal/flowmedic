# Bit slices, masks, and signedness

- A slice picks bits. A slice narrower than the value's real range silently drops high bits, so only large values misbehave.
- Comparing only some bits of a value can alias distinct values (for example, a value equal to 2^k compares equal to 0 in its low k bits).
- `$signed(a) < $signed(b)` and `a < b` differ only when the operands' top bits differ. Use the one the specification asks for.
- Reductions: `|x` is "any bit set", `&x` is "all bits set", `~|x` is "all zero".

Bugs like these pass most tests and fail a narrow range of inputs. Look at which input values fail and how they differ from the ones that pass.
