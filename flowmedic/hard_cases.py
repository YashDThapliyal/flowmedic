"""Hard tier: hand-written bugs that a single look at the logs and code should not solve.

Added after the first dev eval, where the one-shot baseline fixed 94% of the normal cases
(owner's rule: >= 85% means the benchmark is too easy). Four kinds, six bugs each:

- cross_module: the bug is in a submodule (stopwatch's prescaler or bcd_digit) but the
  failing test reports a top-level output (ones/tens/minute).
- two_site:     two edits that both have to be fixed; reverting either one alone still fails.
- subtle_logic: lint and synthesis pass; simulation fails only in a narrow situation
  (a dropped mask bit, an off-by-one only at wraparound, a reset bug seen after N cycles).
- synth_only:   lint and simulation pass, only synthesis fails (an equivalent duplicate
  driver left behind by a refactor: Icarus resolves it, Yosys rejects it).

Every bug is validated automatically (`validate_hard`); one that does not behave as its
kind promises raises, because these are hand-written and must be fixed, not dropped.
"""
from __future__ import annotations

from dataclasses import dataclass

from flowmedic.checks import ChecksResult

KINDS = ("cross_module", "two_site", "subtle_logic", "synth_only")   # hard tier; other tiers add "e2e"


@dataclass(frozen=True)
class Edit:
    file: str       # e.g. "rtl/prescaler.v"
    old: str        # exact text that must appear exactly once
    new: str


@dataclass(frozen=True)
class HardBug:
    design: str
    kind: str
    category: str   # lint | logic | synth
    description: str
    edits: tuple[Edit, ...]


def _e(file: str, old: str, new: str) -> Edit:
    return Edit(file, old, new)


HARD_BUGS: tuple[HardBug, ...] = (
    # ------------------------------------------------ cross_module (stopwatch)
    HardBug("stopwatch", "cross_module", "logic",
            "prescaler ticks one cycle early in its period (compares against LAST - 1)",
            (_e("rtl/prescaler.v", "assign tick = en && (cnt == LAST);", "assign tick = en && (cnt == LAST - 1'b1);"),)),
    HardBug("stopwatch", "cross_module", "logic",
            "prescaler counts even while paused (enable dropped from the counter)",
            (_e("rtl/prescaler.v", "        else if (en)\n            cnt <=", "        else\n            cnt <="),)),
    HardBug("stopwatch", "cross_module", "logic",
            "bcd_digit carry ignores inc, so the next digit advances every cycle the digit sits at MAX",
            (_e("rtl/bcd_digit.v", "assign carry = inc && (digit == TOP);", "assign carry = (digit == TOP);"),)),
    HardBug("stopwatch", "cross_module", "logic",
            "bcd_digit wraps one count late (> TOP instead of == TOP), so a digit reaches MAX+1",
            (_e("rtl/bcd_digit.v", "digit <= (digit == TOP) ? 4'd0 : digit + 4'd1;",
                "digit <= (digit > TOP) ? 4'd0 : digit + 4'd1;"),)),
    HardBug("stopwatch", "cross_module", "logic",
            "prescaler LAST computed as DIV instead of DIV - 1, which truncates to 0 and ticks every cycle",
            (_e("rtl/prescaler.v", "localparam integer LAST_I = DIV - 1;", "localparam integer LAST_I = DIV;"),)),
    HardBug("stopwatch", "cross_module", "logic",
            "bcd_digit reloads 1 instead of 0 when it wraps",
            (_e("rtl/bcd_digit.v", "digit <= (digit == TOP) ? 4'd0 : digit + 4'd1;",
                "digit <= (digit == TOP) ? 4'd1 : digit + 4'd1;"),)),

    # ------------------------------------------------ two_site
    HardBug("counter", "two_site", "logic",
            "down-wrap goes to all ones instead of MAX, and wrap flag uses the wrong direction",
            (_e("rtl/counter.v", "if (at_bottom) count <= TOP;", "if (at_bottom) count <= {WIDTH{1'b1}};"),
             _e("rtl/counter.v", "assign wrap = en && (up ? at_top : at_bottom);",
                "assign wrap = en && (up ? at_bottom : at_top);"))),
    HardBug("fifo", "two_site", "logic",
            "full asserts one entry early, and reads are no longer blocked when empty",
            (_e("rtl/fifo.v", "assign full  = (count == DEPTH_V);", "assign full  = (count == DEPTH_V - 1'b1);"),
             _e("rtl/fifo.v", "wire do_read  = rd_en && !empty;", "wire do_read  = rd_en;"))),
    HardBug("pwm", "two_site", "logic",
            "output high for duty+1 cycles (<= instead of <), and period_start marks the last cycle",
            (_e("rtl/pwm.v", "assign pwm_out      = en && (cnt < duty_q);", "assign pwm_out      = en && (cnt <= duty_q);"),
             _e("rtl/pwm.v", "assign period_start = en && (cnt == {WIDTH{1'b0}});",
                "assign period_start = en && last_cycle;"))),
    HardBug("traffic_fsm", "two_site", "logic",
            "green and yellow phase lengths swapped (EW green ends at Y_LAST, NS yellow at G_LAST)",
            (_e("rtl/traffic_fsm.v", "EW_GREEN:  if (timer == G_LAST)", "EW_GREEN:  if (timer == Y_LAST)"),
             _e("rtl/traffic_fsm.v", "NS_YELLOW: if (timer == Y_LAST)", "NS_YELLOW: if (timer == G_LAST)"))),
    HardBug("alu", "two_site", "logic",
            "shift directions swapped between OP_SHL and OP_SHR",
            (_e("rtl/alu.v", "OP_SHL: result = a << b[SW-1:0];", "OP_SHL: result = a >> b[SW-1:0];"),
             _e("rtl/alu.v", "OP_SHR: result = a >> b[SW-1:0];", "OP_SHR: result = a << b[SW-1:0];"))),
    HardBug("stopwatch", "two_site", "logic",
            "tens digit configured as MAX 9 and the ones digit as MAX 5",
            (_e("rtl/stopwatch.v", "bcd_digit #(.MAX(9)) u_ones", "bcd_digit #(.MAX(5)) u_ones"),
             _e("rtl/stopwatch.v", "bcd_digit #(.MAX(5)) u_tens", "bcd_digit #(.MAX(9)) u_tens"))),

    # ------------------------------------------------ subtle_logic
    HardBug("alu", "subtle_logic", "logic",
            "SHL masks the shift amount with b[1:0] instead of b[SW-1:0], so shifts of 4..7 are wrong",
            (_e("rtl/alu.v", "OP_SHL: result = a << b[SW-1:0];", "OP_SHL: result = a << b[1:0];"),)),
    HardBug("alu", "subtle_logic", "logic",
            "SLT compares as signed, which is wrong only when the operands' top bits differ",
            (_e("rtl/alu.v", "OP_SLT: result = {{(WIDTH-1){1'b0}}, (a < b)};",
                "OP_SLT: result = {{(WIDTH-1){1'b0}}, ($signed(a) < $signed(b))};"),)),
    HardBug("counter", "subtle_logic", "logic",
            "down-wrap reloads MAX-1 instead of MAX (off by one only at wraparound)",
            (_e("rtl/counter.v", "if (at_bottom) count <= TOP;", "if (at_bottom) count <= TOP - 1'b1;"),)),
    HardBug("fifo", "subtle_logic", "logic",
            "empty compares only the low count bits, so a full FIFO also looks empty",
            (_e("rtl/fifo.v", "assign empty = (count == {(AW+1){1'b0}});", "assign empty = (count[AW-1:0] == {AW{1'b0}});"),)),
    HardBug("traffic_fsm", "subtle_logic", "logic",
            "phase timer resets to 2, so only the first green after reset is 2 cycles short",
            (_e("rtl/traffic_fsm.v", "state <= NS_GREEN;\n            timer <= 4'd0;",
                "state <= NS_GREEN;\n            timer <= 4'd2;"),)),
    HardBug("pwm", "subtle_logic", "logic",
            "duty_q resets to all ones; visible only if the PWM is enabled right after reset",
            (_e("rtl/pwm.v", "            cnt    <= {WIDTH{1'b0}};\n            duty_q <= {WIDTH{1'b0}};\n        end else if (!en)",
                "            cnt    <= {WIDTH{1'b0}};\n            duty_q <= {WIDTH{1'b1}};\n        end else if (!en)"),)),

    # ------------------------------------------------ synth_only (equivalent duplicate drivers)
    HardBug("fifo", "synth_only", "synth",
            "full has a second, equivalent driver (count[AW]) left from a refactor",
            (_e("rtl/fifo.v", "assign full  = (count == DEPTH_V);",
                "assign full  = (count == DEPTH_V);\n    assign full  = count[AW];"),)),
    HardBug("uart_tx", "synth_only", "synth",
            "busy has a second, equivalent driver (|state)",
            (_e("rtl/uart_tx.v", "assign busy = (state != IDLE);", "assign busy = (state != IDLE);\n    assign busy = |state;"),)),
    HardBug("alu", "synth_only", "synth",
            "zero has a second, equivalent driver (~|result)",
            (_e("rtl/alu.v", "assign zero = (result == {WIDTH{1'b0}});",
                "assign zero = (result == {WIDTH{1'b0}});\n    assign zero = ~|result;"),)),
    HardBug("pwm", "synth_only", "synth",
            "period_start has a second, equivalent driver",
            (_e("rtl/pwm.v", "assign period_start = en && (cnt == {WIDTH{1'b0}});",
                "assign period_start = en && (cnt == {WIDTH{1'b0}});\n    assign period_start = en & ~|cnt;"),)),
    HardBug("counter", "synth_only", "synth",
            "wrap has a second, equivalent driver written with if/else logic operators",
            (_e("rtl/counter.v", "assign wrap = en && (up ? at_top : at_bottom);",
                "assign wrap = en && (up ? at_top : at_bottom);\n    assign wrap = (en & up & at_top) | (en & ~up & at_bottom);"),)),
    HardBug("stopwatch", "synth_only", "synth",
            "prescaler tick has a second, equivalent driver",
            (_e("rtl/prescaler.v", "assign tick = en && (cnt == LAST);",
                "assign tick = en && (cnt == LAST);\n    assign tick = en & (cnt == LAST);"),)),
)


# Scale tier (phase 11.2): hand-written bugs in the rv32_soc glue around the PicoRV32 core.
SCALE_BUGS: tuple[HardBug, ...] = (
    HardBug("rv32_soc", "cross_module", "logic",
            "RAM byte lane 1 stores the wrong byte of wdata (wdata[7:0] instead of wdata[15:8])",
            (_e("rtl/soc_ram.v", "if (wstrb[1]) mem[addr][15: 8] <= wdata[15: 8];",
                "if (wstrb[1]) mem[addr][15: 8] <= wdata[ 7: 0];"),)),
    HardBug("rv32_soc", "two_site", "logic",
            "I/O block decoded at 0x2xxx_xxxx and the done register moved to offset 0x8",
            (_e("rtl/rv32_soc.v", "wire sel_io  = (mem_addr[31:28] == 4'h1);", "wire sel_io  = (mem_addr[31:28] == 4'h2);"),
             _e("rtl/soc_io.v", "if (write && addr == 4'h4) done <= 1'b1;", "if (write && addr == 4'h8) done <= 1'b1;"))),
    HardBug("rv32_soc", "synth_only", "synth",
            "mem_ready has a second, equivalent driver left from a refactor",
            (_e("rtl/rv32_soc.v", "assign mem_ready = ram_ready || io_ready;",
                "assign mem_ready = ram_ready || io_ready;\n    assign mem_ready = io_ready | ram_ready;"),)),
)


# End-to-end tier (phase 11.3): bugs inside stream_pipe's submodules; the scoreboard testbench
# only reports "transaction N output mismatch", often many transactions after the cause.
E2E_BUGS: tuple[HardBug, ...] = (
    HardBug("stream_pipe", "e2e", "logic",
            "ALU SHR masks the shift amount with b[1:0], so it is wrong only when the running key has bit 2 set",
            (_e("rtl/alu.v", "OP_SHR: result = a >> b[SW-1:0];", "OP_SHR: result = a >> b[1:0];"),)),
    HardBug("stream_pipe", "e2e", "logic",
            "FIFO empty compares only the low count bits, so a full input FIFO looks empty and the stream stalls",
            (_e("rtl/fifo.v", "assign empty = (count == {(AW+1){1'b0}});", "assign empty = (count[AW-1:0] == {AW{1'b0}});"),)),
)


# Flow/config tier (phase 11.4): the RTL is correct; the build configuration in flow/ is wrong.
FLOW_BUGS: tuple[HardBug, ...] = (
    HardBug("stream_pipe", "flow", "flow", "filelist.f is missing rtl/alu.v",
            (_e("flow/filelist.f", "rtl/alu.v\n", ""),)),
    HardBug("stream_pipe", "flow", "flow", "params.yaml overrides FIFO_DEPTH to 3 (the FIFO needs a power of two)",
            (_e("flow/params.yaml", "  FIFO_DEPTH: 4", "  FIFO_DEPTH: 3"),)),
    HardBug("stream_pipe", "flow", "flow", "params.yaml defines SP_LAST_OP as 4 instead of 5",
            (_e("flow/params.yaml", "  SP_LAST_OP: 5", "  SP_LAST_OP: 4"),)),
    HardBug("stream_pipe", "flow", "flow", "params.yaml no longer defines SP_LAST_OP",
            (_e("flow/params.yaml", "defines:\n  SP_LAST_OP: 5\n", "defines: {}\n"),)),
    HardBug("stream_pipe", "flow", "flow", "filelist.f reads sp_defs.v after stream_pipe.v, so SP_KEY_INIT is undefined",
            (_e("flow/filelist.f", "rtl/sp_defs.v\nrtl/fifo.v\nrtl/counter.v\nrtl/alu.v\nrtl/stream_pipe.v\n",
                "rtl/fifo.v\nrtl/counter.v\nrtl/alu.v\nrtl/stream_pipe.v\nrtl/sp_defs.v\n"),)),
    HardBug("stream_pipe", "flow", "flow", "synth.ys reads sp_defs.v last, so SP_KEY_INIT is undefined in synthesis",
            (_e("flow/synth.ys", "rtl/sp_defs.v rtl/fifo.v rtl/counter.v rtl/alu.v rtl/stream_pipe.v",
                "rtl/fifo.v rtl/counter.v rtl/alu.v rtl/stream_pipe.v rtl/sp_defs.v"),)),
    HardBug("rv32_soc", "flow", "flow", "params.yaml names the reset rst, but the SoC's reset port is resetn",
            (_e("flow/params.yaml", "reset: resetn", "reset: rst"),)),
    HardBug("rv32_soc", "flow", "flow", "params.yaml sets the top module to picorv32 instead of rv32_soc",
            (_e("flow/params.yaml", "top: rv32_soc", "top: picorv32"),)),
    HardBug("rv32_soc", "flow", "flow", "synth.ys synthesizes picorv32 as the top instead of rv32_soc",
            (_e("flow/synth.ys", "hierarchy -check -top rv32_soc", "hierarchy -check -top picorv32"),
             _e("flow/synth.ys", "synth -top rv32_soc", "synth -top picorv32"))),
    HardBug("rv32_soc", "flow", "flow", "filelist.f is missing rtl/soc_io.v",
            (_e("flow/filelist.f", "rtl/soc_io.v\n", ""),)),
)


# ---------------------------------------------------------------- applying and validating

def apply_edits(texts: dict[str, str], edits: tuple[Edit, ...]) -> dict[str, str]:
    """Return new file texts with every edit applied (each `old` must occur exactly once)."""
    out = dict(texts)
    for e in edits:
        count = out[e.file].count(e.old)
        if count != 1:
            raise ValueError(f"edit anchor occurs {count} times in {e.file}: {e.old!r}")
        out[e.file] = out[e.file].replace(e.old, e.new)
    return out


def edit_line(text: str, new: str) -> int:
    """1-based line where `new` starts in the mutated text."""
    return text[: text.index(new)].count("\n") + 1


def kind_problem(bug: HardBug, result: ChecksResult) -> str | None:
    """Why a validated case does not behave as its kind promises (None = fine)."""
    if result.ok:
        return "passes every check"
    if bug.kind == "synth_only" and not (result.lint.ok and result.sim.ok and not result.synth.ok):
        return f"synth_only must pass lint+sim and fail synth (lint={result.lint.ok} sim={result.sim.ok})"
    if bug.kind == "subtle_logic" and not (result.lint.ok and result.synth.ok and not result.sim.ok):
        return f"subtle_logic must fail only sim (lint={result.lint.ok} synth={result.synth.ok})"
    if bug.category == "logic" and result.sim.ok:
        return "logic bug does not fail simulation"
    return None


# Phase 10 extension of the hard tier (owner: at least 30 test cases per hard/scale/e2e tier).
# Same four kinds and the same validation; these cases all go to the test split and are numbered
# from 121 per design, so the 24 original hard cases stay byte-identical.
HARD_BUGS_EXT: tuple[HardBug, ...] = (
    # ------------------------------------------------ cross_module
    HardBug("stopwatch", "cross_module", "logic",
            "bcd_digit resets to 1 instead of 0, so the displayed time starts at 01 (or 11)",
            (_e("rtl/bcd_digit.v", "            digit <= 4'd0;", "            digit <= 4'd1;"),)),
    HardBug("stopwatch", "cross_module", "logic",
            "prescaler counts by two, so it never reaches LAST and the stopwatch never ticks",
            (_e("rtl/prescaler.v", "cnt <= (cnt == LAST) ? {W{1'b0}} : cnt + 1'b1;",
                "cnt <= (cnt == LAST) ? {W{1'b0}} : cnt + 2'd2;"),)),
    HardBug("rv32_soc", "cross_module", "logic",
            "RAM byte lane 2 stores the top byte of wdata (wdata[31:24] instead of wdata[23:16])",
            (_e("rtl/soc_ram.v", "if (wstrb[2]) mem[addr][23:16] <= wdata[23:16];",
                "if (wstrb[2]) mem[addr][23:16] <= wdata[31:24];"),)),
    HardBug("stream_pipe", "cross_module", "logic",
            "the op-sequence counter wraps to 1 instead of 0, so ADD is skipped after the first round",
            (_e("rtl/counter.v", "if (at_top) count <= {WIDTH{1'b0}};",
                "if (at_top) count <= {{(WIDTH-1){1'b0}}, 1'b1};"),)),

    # ------------------------------------------------ two_site
    HardBug("uart_tx", "two_site", "logic",
            "the stop bit is driven low and done never pulses",
            (_e("rtl/uart_tx.v", "tx    <= 1'b1;          // stop bit", "tx    <= 1'b0;          // stop bit"),
             _e("rtl/uart_tx.v", "done  <= 1'b1;", "done  <= 1'b0;"))),
    HardBug("stopwatch", "two_site", "logic",
            "clear no longer restarts the stopwatch, and the tens digit counts prescaler ticks",
            (_e("rtl/stopwatch.v", "wire restart = rst || clear;", "wire restart = rst;"),
             _e("rtl/stopwatch.v", ".inc(ones_carry)", ".inc(tick)"))),
    HardBug("stream_pipe", "two_site", "logic",
            "the first two operations of the sequence are swapped (SUB first, then ADD)",
            (_e("rtl/stream_pipe.v", "4'd0: op = OP_ADD;", "4'd0: op = OP_SUB;"),
             _e("rtl/stream_pipe.v", "4'd1: op = OP_SUB;", "4'd1: op = OP_ADD;"))),
    HardBug("rv32_soc", "two_site", "logic",
            "the I/O block's output port moved to offset 0x4 (the done register's address) in two places",
            (_e("rtl/soc_io.v", "out_valid <= write && (addr == 4'h0);", "out_valid <= write && (addr == 4'h4);"),
             _e("rtl/soc_io.v", "if (write && addr == 4'h0) out_data <= wdata;",
                "if (write && addr == 4'h4) out_data <= wdata;"))),

    # ------------------------------------------------ subtle_logic
    HardBug("stopwatch", "subtle_logic", "logic",
            "the prescaler keeps counting after a pause until it reaches 0, so pausing loses the phase",
            (_e("rtl/prescaler.v", "        else if (en)\n", "        else if (en || cnt != {W{1'b0}})\n"),)),
    HardBug("uart_tx", "subtle_logic", "logic",
            "a start pulse in the cycle done is high is ignored (only back-to-back frames fail)",
            (_e("rtl/uart_tx.v", "if (start) begin", "if (start && !done) begin"),)),
    HardBug("pwm", "subtle_logic", "logic",
            "a new duty value is latched one cycle before the end of the period",
            (_e("rtl/pwm.v", "wire last_cycle = (cnt == {WIDTH{1'b1}});",
                "wire last_cycle = (cnt == {WIDTH{1'b1}} - 1'b1);"),)),

    # ------------------------------------------------ synth_only (equivalent duplicate drivers)
    HardBug("stream_pipe", "synth_only", "synth",
            "in_ready has a second, equivalent driver",
            (_e("rtl/stream_pipe.v", "assign in_ready = !f_full;", "assign in_ready = !f_full;\n    assign in_ready = ~f_full;"),)),
    HardBug("stopwatch", "synth_only", "synth",
            "bcd_digit carry has a second, equivalent driver",
            (_e("rtl/bcd_digit.v", "assign carry = inc && (digit == TOP);",
                "assign carry = inc && (digit == TOP);\n    assign carry = inc & (digit == TOP);"),)),
    HardBug("uart_tx", "synth_only", "synth",
            "bit_end is declared with an assignment and assigned again",
            (_e("rtl/uart_tx.v", "wire bit_end = (clk_cnt == LAST);",
                "wire bit_end = (clk_cnt == LAST);\n    assign bit_end = (clk_cnt == LAST);"),)),
)
