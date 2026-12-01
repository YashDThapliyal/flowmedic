# Bugs across module boundaries

When a design has submodules, the failing check usually reports a top-level output, but the bug can sit in a child module.

Tracing it:
1. In the top module, find which instance drives the failing output.
2. Check that instance's parameter overrides and port connections.
3. Open the child module and apply the usual checks (terminal counts, enables, carry/handshake conditions, reset values).

Reading symptoms: a whole design running at the wrong rate points at whatever generates its timing or enable pulses. A value outside its legal range points at the block that produces it. A downstream stage advancing when it shouldn't points at the upstream handshake or carry. Parameter overrides deserve a look too: a wrong override can break a design whose submodules are all correct.
