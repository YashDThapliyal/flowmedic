# FSM design and FSM bugs

Usual structure: a state register (clocked), next-state logic (combinational, with a default of "stay in the current state"), and outputs decoded from the state.

Common bugs:
- Two states' transitions or outputs exchanged.
- A transition with the wrong condition: inverted, `==` vs `!=`, or the wrong timing constant.
- Missing defaults in the next-state or output logic (latch).
- A per-state timer that is not cleared on state change.

Debugging: map the failing cycle onto the expected state sequence, then decide whether a transition fired early, late, or not at all, and read that transition's condition.
