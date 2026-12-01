# Off-by-one errors

Common places:
- Terminal counts: an N-cycle period ends at count N-1, not N.
- Comparisons: `<` vs `<=`, `>` vs `>=`.
- Wrap-around values: when a counter wraps, the value it reloads must be the intended boundary.
- Status flags compared against the wrong limit, so they assert one step early or late.
- Increment vs decrement.

Debugging: the failing check's expected and actual values, and the cycle, are the best clue. A value that is exactly one away, or an event exactly one cycle early or late, points here. Rerun just the failing test, then check every comparison and constant involving that signal.
