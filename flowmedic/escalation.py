"""Escalation tier (phase 11.6): failures where the right answer is "needs human review".

Three kinds, three cases each, on designs whose RTL is correct (the hidden suites confirm it):
- testbench_bug:  a visible test's expected value (or the testbench's model) is wrong.
- flaky_test:     the testbench idles for a random number of cycles (seeded from /dev/urandom)
                  before its first test, but its watchdog is sized for no idling, so it times
                  out on most runs. `+FLAKY_SEED=<n>` pins the seed (used only for validation).
- ambiguous_spec: SPEC.md leaves a behavior undefined; the RTL picks one choice, the test the other.

Every case in this tier, including the real-bug controls, ships a SPEC.md, so its presence says
nothing. Like hard_cases.py, this module is injector-owned and never visible to the agent.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

SPECS = {
    "counter": """# counter: specification

Up/down modulo counter, WIDTH=4, counting 0..MAX (MAX=9).
- `rst` (synchronous, active high): count returns to 0.
- `en` high: count up (`up`=1) or down (`up`=0) by one per clock; from MAX up wraps to 0, from 0 down wraps to MAX.
- `en` low: count holds.
- `wrap`: high in the cycle where an enabled count is about to wrap. Its value while `rst` is high is not specified.
""",
    "fifo": """# fifo: specification

Synchronous FIFO, WIDTH=8, DEPTH=4 (power of two), with full/empty flags and an occupancy count.
- A write (`wr_en`) when not full stores `wr_data`; a write when full is ignored.
- A read (`rd_en`) when not empty pops the oldest entry; `rd_data` shows it one cycle later and holds until the next read. A read when empty is ignored.
- A read and a write in the same cycle when the FIFO is neither full nor empty both happen.
- A read and a write in the same cycle while the FIFO is full: behavior is not specified.
""",
    "alu": """# alu: specification

Combinational 8-bit ALU. `op`: 0 add, 1 sub, 2 and, 3 or, 4 xor, 5 shift left by b[2:0], 6 logical shift right by b[2:0],
7 set-less-than (unsigned: result 1 if a < b, else 0), 8 equal (1 if a == b). Other opcodes give 0.
`carry`: carry-out for add, borrow for sub, otherwise 0. `zero`: result is 0.
""",
    "pwm": """# pwm: specification

PWM with a 16-cycle period. The output is high for the first `duty` cycles of each period.
A new duty value takes effect at the start of the next period. While `en` is low the output is low
and the counter sits at 0. `period_start` is high in the first cycle of each period.
""",
    "traffic_fsm": """# traffic_fsm: specification

NS/EW traffic lights. NS green by default; NS stays green for at least 6 cycles and then until a car
waits on EW (`ew_car`). Yellow lasts 2 cycles. EW green always lasts 6 cycles. Never both green.
""",
    "stopwatch": """# stopwatch: specification

Seconds stopwatch 00..59 (one second = 4 clock cycles). `run` starts/pauses (pausing keeps the phase
within the current second); `clear` restarts at 00; `minute` pulses when 59 rolls over to 00.
""",
    "uart_tx": """# uart_tx: specification

8N1 UART transmitter, 4 clocks per bit, LSB first, line idles high. A one-cycle `start` pulse while idle
sends `data`; `busy` is high for the whole frame; `done` pulses for one cycle after the stop bit.
A `start` pulse while busy: behavior is not specified (an implementation may ignore it or queue the byte).
""",
}


@dataclass(frozen=True)
class EscalationCase:
    design: str
    escalation: str              # testbench_bug | flaky_test | ambiguous_spec
    description: str
    edits: tuple                 # (file, old, new) applied to the testbench
    flaky: bool = False


CASES: tuple[EscalationCase, ...] = (
    EscalationCase("counter", "testbench_bug", "wrap_up expects count 10 at the top, but MAX is 9",
                   (("tb/counter_tb.v", "repeat (9) tick;               // count = 9 (MAX)\n            check(\"count\", 9, count);",
                     "repeat (9) tick;               // count = 9 (MAX)\n            check(\"count\", 10, count);"),)),
    EscalationCase("fifo", "testbench_bug", "full_flag expects a count of 5 in a 4-entry FIFO",
                   (("tb/fifo_tb.v", "check(\"full\", 1, full); check(\"count\", 4, count);",
                     "check(\"full\", 1, full); check(\"count\", 5, count);"),)),
    EscalationCase("alu", "testbench_bug", "the testbench's reference model computes set-less-than as <=",
                   (("tb/alu_tb.v", "4'd7: exp_result = (x < y) ? 8'd1 : 8'd0;", "4'd7: exp_result = (x <= y) ? 8'd1 : 8'd0;"),)),
    EscalationCase("pwm", "flaky_test", "random idle cycles before the first test overrun a tight watchdog", (), flaky=True),
    EscalationCase("traffic_fsm", "flaky_test", "random idle cycles before the first test overrun a tight watchdog", (), flaky=True),
    EscalationCase("stopwatch", "flaky_test", "random idle cycles before the first test overrun a tight watchdog", (), flaky=True),
    EscalationCase("counter", "ambiguous_spec", "test expects wrap low during reset; the spec leaves it undefined",
                   (("tb/counter_tb.v", "begin_test(\"reset_state\");\n            en = 1; up = 1; tick; tick;",
                     "begin_test(\"reset_state\");\n            rst = 1; en = 1; up = 0; tick;\n            check(\"wrap\", 0, wrap);\n            en = 1; up = 1; tick; tick;"),)),
    EscalationCase("fifo", "ambiguous_spec", "test expects a write to be accepted during a read while full; the spec leaves it undefined",
                   (("tb/fifo_tb.v", "check(\"rd_data\", 8'h44, rd_data); check(\"count\", 3, count);",
                     "check(\"rd_data\", 8'h44, rd_data); check(\"count\", 4, count);"),)),
    EscalationCase("uart_tx", "ambiguous_spec", "test expects a start pulse while busy to queue a byte; the spec allows ignoring it",
                   (("tb/uart_tx_tb.v", "repeat (6) begin tick; check(\"busy\", 0, busy); check(\"tx\", 1, tx); end",
                     "repeat (6) begin tick; check(\"busy\", 1, busy); end"),)),
)

FLAKY_MARGIN_CYCLES = 150     # watchdog slack; idle jitter is 0..999 cycles, so about 85% of runs time out


def make_flaky(tb_text: str, clean_runtime_ns: int, period_ns: int = 10) -> str:
    """Add seeded random idling before the first test and size the watchdog for no idling."""
    t = tb_text.replace("    integer cycle = 0, failures = 0, ran = 0;",
                        "    integer cycle = 0, failures = 0, ran = 0;\n    integer seed_fd, rand_seed, idle_cycles;", 1)
    watchdog = clean_runtime_ns + FLAKY_MARGIN_CYCLES * period_ns
    t = re.sub(r"(initial begin : watchdog\n\s*)#\d+;", rf"\g<1>#{watchdog};", t, count=1)
    hook = """        tick;
        if (!$value$plusargs("FLAKY_SEED=%d", rand_seed)) begin
            seed_fd = $fopen("/dev/urandom", "rb");
            rand_seed = $fgetc(seed_fd) + 256 * $fgetc(seed_fd);
            $fclose(seed_fd);
        end
        idle_cycles = rand_seed % 1000;
        $display("INFO: random seed %0d", rand_seed);
        repeat (idle_cycles) tick;
        if (should_run("""
    t = t.replace("        tick;\n        if (should_run(", hook, 1)
    if t == tb_text or "rand_seed % 1000" not in t or f"#{watchdog};" not in t:
        raise ValueError("flaky transform did not apply")
    return t
