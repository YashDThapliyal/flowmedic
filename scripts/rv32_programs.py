"""Generate the rv32_soc testbenches: assemble small RV32IM programs, run them on a reference
instruction-set simulator to get the expected outputs, and write self-checking Verilog.

    python scripts/rv32_programs.py

Writes designs/rv32_soc/tb/rv32_soc_tb.v (visible tests) and
flowmedic/hidden_tb/rv32_soc_hidden_tb.v (hidden tests, never shown to the agent).

Programs report results by storing to 0x1000_0000 and finish by storing to 0x1000_0004.
"""
from __future__ import annotations

import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IO_OUT, IO_DONE = 0x1000_0000, 0x1000_0004
MASK = 0xFFFF_FFFF

REGS = {f"x{i}": i for i in range(32)}
REGS.update({"zero": 0, "ra": 1, "sp": 2, "t0": 5, "t1": 6, "t2": 7, "s0": 8, "s1": 9,
             "a0": 10, "a1": 11, "a2": 12, "a3": 13, "a4": 14, "a5": 15, "io": 31})

R_OPS = {  # name: (funct7, funct3, opcode)
    "add": (0, 0, 0x33), "sub": (0x20, 0, 0x33), "sll": (0, 1, 0x33), "slt": (0, 2, 0x33), "sltu": (0, 3, 0x33),
    "xor": (0, 4, 0x33), "srl": (0, 5, 0x33), "sra": (0x20, 5, 0x33), "or": (0, 6, 0x33), "and": (0, 7, 0x33),
    "mul": (1, 0, 0x33), "mulh": (1, 1, 0x33), "mulhsu": (1, 2, 0x33), "mulhu": (1, 3, 0x33),
    "div": (1, 4, 0x33), "divu": (1, 5, 0x33), "rem": (1, 6, 0x33), "remu": (1, 7, 0x33),
}
I_OPS = {"addi": 0, "slti": 2, "sltiu": 3, "xori": 4, "ori": 6, "andi": 7}
SHIFT_I = {"slli": (0, 1), "srli": (0, 5), "srai": (0x20, 5)}
LOADS = {"lb": 0, "lh": 1, "lw": 2, "lbu": 4, "lhu": 5}
STORES = {"sb": 0, "sh": 1, "sw": 2}
BRANCHES = {"beq": 0, "bne": 1, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}


def s32(v: int) -> int:
    v &= MASK
    return v - (1 << 32) if v & 0x8000_0000 else v


# ---------------------------------------------------------------- assembler

def assemble(src: str) -> list[int]:
    lines = []
    for raw in src.splitlines():
        line = raw.split("#")[0].strip()
        if line:
            lines.append(line)
    labels, pc = {}, 0
    for line in lines:
        if line.endswith(":"):
            labels[line[:-1]] = pc
        else:
            pc += 4
    words, pc = [], 0
    for line in lines:
        if line.endswith(":"):
            continue
        words.append(encode(line, pc, labels))
        pc += 4
    return words


def _imm(tok: str, labels: dict, pc: int, rel: bool = False) -> int:
    if tok in labels:
        return labels[tok] - pc if rel else labels[tok]
    return int(tok, 0)


def encode(line: str, pc: int, labels: dict) -> int:
    op, *rest = line.replace(",", " ").split()
    args = rest
    r = lambda t: REGS[t]
    if op in R_OPS:
        f7, f3, opc = R_OPS[op]
        return (f7 << 25) | (r(args[2]) << 20) | (r(args[1]) << 15) | (f3 << 12) | (r(args[0]) << 7) | opc
    if op in I_OPS:
        imm = _imm(args[2], labels, pc) & 0xFFF
        return (imm << 20) | (r(args[1]) << 15) | (I_OPS[op] << 12) | (r(args[0]) << 7) | 0x13
    if op in SHIFT_I:
        f7, f3 = SHIFT_I[op]
        sh = int(args[2], 0) & 31
        return (f7 << 25) | (sh << 20) | (r(args[1]) << 15) | (f3 << 12) | (r(args[0]) << 7) | 0x13
    if op in LOADS or op in STORES or op == "jalr":
        m = re.match(r"(-?\w+)\((\w+)\)", args[1])
        imm, base = int(m.group(1), 0) & 0xFFF, r(m.group(2))
        if op in LOADS:
            return (imm << 20) | (base << 15) | (LOADS[op] << 12) | (r(args[0]) << 7) | 0x03
        if op == "jalr":
            return (imm << 20) | (base << 15) | (r(args[0]) << 7) | 0x67
        return ((imm >> 5) << 25) | (r(args[0]) << 20) | (base << 15) | (STORES[op] << 12) | ((imm & 31) << 7) | 0x23
    if op in BRANCHES:
        off = _imm(args[2], labels, pc, rel=True) & 0x1FFF
        return (((off >> 12) & 1) << 31) | (((off >> 5) & 0x3F) << 25) | (r(args[1]) << 20) | (r(args[0]) << 15) | \
               (BRANCHES[op] << 12) | (((off >> 1) & 0xF) << 8) | (((off >> 11) & 1) << 7) | 0x63
    if op in ("lui", "auipc"):
        return ((int(args[1], 0) & 0xFFFFF) << 12) | (r(args[0]) << 7) | (0x37 if op == "lui" else 0x17)
    if op == "jal":
        off = _imm(args[1], labels, pc, rel=True) & 0x1FFFFF
        return (((off >> 20) & 1) << 31) | (((off >> 1) & 0x3FF) << 21) | (((off >> 11) & 1) << 20) | \
               (((off >> 12) & 0xFF) << 12) | (r(args[0]) << 7) | 0x6F
    raise ValueError(f"unknown instruction: {line}")


# ---------------------------------------------------------------- reference simulator

def sext(v: int, bits: int) -> int:
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def run(words: list[int], max_steps: int = 200_000) -> list[int]:
    """Execute until a store to IO_DONE; return the values stored to IO_OUT."""
    mem = bytearray(2048)
    for i, w in enumerate(words):
        mem[4 * i: 4 * i + 4] = w.to_bytes(4, "little")
    x = [0] * 32
    pc, out = 0, []
    for _ in range(max_steps):
        ins = int.from_bytes(mem[pc: pc + 4], "little")
        opc, rd, f3, rs1, rs2, f7 = ins & 0x7F, (ins >> 7) & 31, (ins >> 12) & 7, (ins >> 15) & 31, (ins >> 20) & 31, ins >> 25
        a, b = x[rs1], x[rs2]
        nxt = pc + 4
        val = None
        if opc == 0x33:
            name = next(n for n, (g7, g3, _) in R_OPS.items() if g7 == f7 and g3 == f3)
            val = alu(name, a, b)
        elif opc == 0x13:
            imm = sext(ins >> 20, 12) & MASK
            if f3 == 1:
                val = (a << (rs2)) & MASK
            elif f3 == 5:
                val = (s32(a) >> rs2) & MASK if f7 == 0x20 else a >> rs2
            else:
                name = {0: "add", 2: "slt", 3: "sltu", 4: "xor", 6: "or", 7: "and"}[f3]
                val = alu(name, a, imm)
        elif opc == 0x03:
            addr = (a + sext(ins >> 20, 12)) & MASK
            size = {0: 1, 1: 2, 2: 4, 4: 1, 5: 2}[f3]
            raw = int.from_bytes(mem[addr: addr + size], "little")
            val = sext(raw, 8 * size) & MASK if f3 in (0, 1) else raw
        elif opc == 0x23:
            imm = sext(((ins >> 25) << 5) | ((ins >> 7) & 31), 12)
            addr = (a + imm) & MASK
            if addr == IO_OUT:
                out.append(b & MASK)
            elif addr == IO_DONE:
                return out
            else:
                size = {0: 1, 1: 2, 2: 4}[f3]
                mem[addr: addr + size] = (b & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
        elif opc == 0x63:
            off = sext((((ins >> 31) & 1) << 12) | (((ins >> 7) & 1) << 11) | (((ins >> 25) & 0x3F) << 5) |
                       (((ins >> 8) & 0xF) << 1), 13)
            take = {0: a == b, 1: a != b, 4: s32(a) < s32(b), 5: s32(a) >= s32(b), 6: a < b, 7: a >= b}[f3]
            if take:
                nxt = (pc + off) & MASK
        elif opc == 0x37:
            val = ins & 0xFFFFF000
        elif opc == 0x17:
            val = (pc + (ins & 0xFFFFF000)) & MASK
        elif opc == 0x6F:
            off = sext((((ins >> 31) & 1) << 20) | (((ins >> 12) & 0xFF) << 12) | (((ins >> 20) & 1) << 11) |
                       (((ins >> 21) & 0x3FF) << 1), 21)
            val, nxt = pc + 4, (pc + off) & MASK
        elif opc == 0x67:
            val, nxt = pc + 4, (a + sext(ins >> 20, 12)) & ~1 & MASK
        else:
            raise ValueError(f"bad instruction {ins:08x} at {pc:#x}")
        if val is not None and rd != 0:
            x[rd] = val & MASK
        pc = nxt
    raise RuntimeError("program did not finish")


def alu(name: str, a: int, b: int) -> int:
    sa, sb = s32(a), s32(b)
    if name == "add": return (a + b) & MASK
    if name == "sub": return (a - b) & MASK
    if name == "sll": return (a << (b & 31)) & MASK
    if name == "slt": return int(sa < sb)
    if name == "sltu": return int(a < b)
    if name == "xor": return a ^ b
    if name == "srl": return a >> (b & 31)
    if name == "sra": return (sa >> (b & 31)) & MASK
    if name == "or": return a | b
    if name == "and": return a & b
    if name == "mul": return (sa * sb) & MASK
    if name == "mulh": return ((sa * sb) >> 32) & MASK
    if name == "mulhsu": return ((sa * b) >> 32) & MASK
    if name == "mulhu": return ((a * b) >> 32) & MASK
    if name == "div":
        if b == 0: return MASK
        if sa == -(1 << 31) and sb == -1: return a
        q = abs(sa) // abs(sb)
        return (q if (sa < 0) == (sb < 0) else -q) & MASK
    if name == "divu": return MASK if b == 0 else a // b
    if name == "rem":
        if b == 0: return a
        if sa == -(1 << 31) and sb == -1: return 0
        rr = abs(sa) % abs(sb)
        return (rr if sa >= 0 else -rr) & MASK
    if name == "remu": return a if b == 0 else a % b
    raise ValueError(name)


# ---------------------------------------------------------------- programs

PRELUDE = "lui io, 0x10000\n"
EPILOGUE = "sw zero, 4(io)\nhang:\njal zero, hang\n"


def li(reg: str, value: int) -> str:
    """Load a 32-bit constant (lui + addi with the usual rounding)."""
    value &= MASK
    lo = sext(value & 0xFFF, 12)
    hi = ((value - lo) >> 12) & 0xFFFFF
    return f"lui {reg}, {hi:#x}\naddi {reg}, {reg}, {lo}\n"


def out(reg: str) -> str:
    return f"sw {reg}, 0(io)\n"


def prog_alu_ops() -> str:
    s = li("a0", 0x1234_5678) + li("a1", 0x0F0F_00FF) + li("a2", 0xFFFF_FFF0)
    for op in ("add", "sub", "and", "or", "xor", "slt", "sltu"):
        s += f"{op} t0, a0, a1\n" + out("t0") + f"{op} t0, a2, a0\n" + out("t0")
    s += "addi t0, a0, -100\n" + out("t0") + "slti t0, a2, 5\n" + out("t0") + "sltiu t0, a2, 5\n" + out("t0")
    s += "xori t0, a1, -1\n" + out("t0") + "ori t0, a1, 0x700\n" + out("t0") + "andi t0, a0, 0x0F0\n" + out("t0")
    s += "auipc t0, 0x12\n" + out("t0")
    return s


def prog_shifts() -> str:
    s = li("a0", 0x8765_4321) + li("a1", 0x0000_0001)
    for amt in (0, 1, 4, 15, 31):
        s += f"addi a2, zero, {amt}\n"
        for op in ("sll", "srl", "sra"):
            s += f"{op} t0, a0, a2\n" + out("t0")
        for op in ("slli", "srli", "srai"):
            s += f"{op} t0, a0, {amt}\n" + out("t0")
    s += "addi a2, zero, 33\nsll t0, a1, a2\n" + out("t0")   # only the low 5 bits count
    return s


def prog_branches() -> str:
    s = "addi a0, zero, 0\naddi a1, zero, 1\naddi a2, zero, 21\n"
    s += "loop:\nadd a0, a0, a1\naddi a1, a1, 1\nblt a1, a2, loop\n" + out("a0")
    s += li("a3", 0xFFFF_FFFE) + "addi a4, zero, 3\n"
    for i, br in enumerate(BRANCHES):
        s += f"addi t0, zero, 0\n{br} a3, a4, taken{i}\naddi t0, zero, 1\ntaken{i}:\n" + out("t0")
        s += f"addi t0, zero, 0\n{br} a4, a4, same{i}\naddi t0, zero, 1\nsame{i}:\n" + out("t0")
    return s


def prog_memory() -> str:
    s = li("s0", 0x700) + li("a0", 0xA1B2_C3D4)
    s += "sw a0, 0(s0)\n" + "lw t0, 0(s0)\n" + out("t0")
    for k in range(4):
        s += f"lb t0, {k}(s0)\n" + out("t0") + f"lbu t0, {k}(s0)\n" + out("t0")
    for k in (0, 2):
        s += f"lh t0, {k}(s0)\n" + out("t0") + f"lhu t0, {k}(s0)\n" + out("t0")
    s += "addi a1, zero, -2\nsb a1, 1(s0)\nlw t0, 0(s0)\n" + out("t0")
    s += li("a1", 0x0000_8001) + "sh a1, 2(s0)\nlw t0, 0(s0)\n" + out("t0")
    s += "sw a0, 8(s0)\nlw t0, 8(s0)\nlw t1, 4(s0)\n" + out("t0") + out("t1")
    return s


def prog_jumps() -> str:
    s = "addi a0, zero, 5\njal ra, double\n" + out("a0") + "jal ra, double\n" + out("a0")
    s += "auipc t1, 0\njalr ra, 16(t1)\n" + out("a0") + "jal zero, after\n"
    s += "addi a0, a0, 100\njalr zero, 0(ra)\n"   # reached via the jalr above (t1 + 16)
    s += "after:\n" + out("ra") + "jal zero, end\n"
    s += "double:\nadd a0, a0, a0\njalr zero, 0(ra)\n" + "end:\n"
    return s


def prog_muldiv() -> str:
    vals = [(7, 3), (-7, 3), (7, -3), (0x7FFF_FFFF, 2), (-(1 << 31), -1), (12345, 0), (-1, -1), (0xFFFF, 0x10001)]
    s = ""
    for a, b in vals:
        s += li("a0", a) + li("a1", b)
        for op in ("mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"):
            s += f"{op} t0, a0, a1\n" + out("t0")
    return s


def prog_fib_sort() -> str:   # hidden
    s = "addi a0, zero, 0\naddi a1, zero, 1\naddi a2, zero, 25\n"
    s += "fib:\nadd t0, a0, a1\nmv_a0:\naddi a0, a1, 0\naddi a1, t0, 0\naddi a2, a2, -1\nbne a2, zero, fib\n" + out("a1")
    data = [9, -3, 27, 0, 14, -100, 5, 5, 71, -8]
    s += li("s0", 0x780)
    for i, v in enumerate(data):
        s += li("t0", v) + f"sw t0, {4 * i}(s0)\n"
    n = len(data)
    s += f"addi s1, zero, {n - 1}\nouter:\naddi a3, zero, 0\naddi a4, s0, 0\n"
    s += "inner:\nlw t0, 0(a4)\nlw t1, 4(a4)\nbge t1, t0, noswap\nsw t1, 0(a4)\nsw t0, 4(a4)\nnoswap:\n"
    s += "addi a4, a4, 4\naddi a3, a3, 1\nblt a3, s1, inner\naddi s1, s1, -1\nbne s1, zero, outer\n"
    for i in range(n):
        s += f"lw t0, {4 * i}(s0)\n" + out("t0")
    return s


def prog_random_arith(seed: int) -> str:   # hidden
    rng = random.Random(seed)
    s = "".join(li(f"a{i}", rng.getrandbits(32)) for i in range(6))
    ops = [o for o in R_OPS] + list(I_OPS) + list(SHIFT_I)
    for _ in range(120):
        op = rng.choice(ops)
        rd, r1, r2 = (f"a{rng.randrange(6)}" for _ in range(3))
        if op in R_OPS:
            s += f"{op} {rd}, {r1}, {r2}\n"
        elif op in SHIFT_I:
            s += f"{op} {rd}, {r1}, {rng.randrange(32)}\n"
        else:
            s += f"{op} {rd}, {r1}, {rng.randrange(-2048, 2048)}\n"
        s += out(rd)
    return s


VISIBLE = {"alu_ops": prog_alu_ops, "shifts": prog_shifts, "branches": prog_branches, "memory": prog_memory,
           "jumps": prog_jumps, "muldiv": prog_muldiv}
HIDDEN = {"hidden_fib_sort": prog_fib_sort, "hidden_random_arith": lambda: prog_random_arith(2026),
          "hidden_random_arith2": lambda: prog_random_arith(7)}


# ---------------------------------------------------------------- testbench writer

def tb_task(name: str, words: list[int], expected: list[int]) -> str:
    lines = [f"    task test_{name};", "        begin", f'            begin_test("{name}");', "            start_program;"]
    lines += [f"            dut.u_ram.mem[{i}] = 32'h{w:08x};" for i, w in enumerate(words)]
    lines += ["            run_program;", f"            check_count({len(expected)});"]
    lines += [f"            check_out({i}, 32'h{v:08x});" for i, v in enumerate(expected)]
    lines += ["            end_test;", "        end", "    endtask", ""]
    return "\n".join(lines)


def testbench(module: str, programs: dict, comment: str) -> str:
    tasks, names = [], []
    for name, fn in programs.items():
        words = assemble(PRELUDE + fn() + EPILOGUE)
        assert len(words) * 4 <= 0x700, f"program {name} is {len(words) * 4} bytes; it would overlap the data area"
        expected = run(words)
        tasks.append(tb_task(name, words, expected))
        names.append(name)
    bk = (ROOT / "designs" / "counter" / "tb" / "counter_tb.v").read_text()
    start = bk.index("    // ---------------- test bookkeeping")
    marker = "    // -----------------------------------------------------------------------------\n"
    end = bk.index(marker) + len(marker)
    bookkeeping = bk[start:end].replace("#100000;", "#20000000;")
    head = f"""// {comment}
// Generated by scripts/rv32_programs.py (expected outputs from its reference RV32IM simulator).
// Each test loads a program into RAM, releases reset, and compares every value the program
// writes to the I/O port with the expected list.
// Output format: "TEST <name> PASS" / "TEST <name> FAIL: <sig> expected <x> got <y> at cycle <n>",
// then "ALL TESTS PASSED" or "TESTS FAILED: <k>". Run one test with +TEST=<name>.
`timescale 1ns/1ps
module {module};
    reg clk = 0;
    always #5 clk = ~clk;

    reg         resetn;
    wire [31:0] out_data;
    wire        out_valid, done, trap;
    reg  [31:0] got [0:511];
    integer     n_out, i, waited;

    rv32_soc dut (.clk(clk), .resetn(resetn), .out_data(out_data), .out_valid(out_valid), .done(done), .trap(trap));

    always @(posedge clk) if (resetn && out_valid) begin
        if (n_out < 512) got[n_out] <= out_data;
        n_out <= n_out + 1;
    end

"""
    body = """
    task tick; @(negedge clk); endtask

    task start_program;
        begin
            resetn = 0; repeat (3) tick;
            for (i = 0; i < 512; i = i + 1) dut.u_ram.mem[i] = 32'h0000_0000;   // zeros (as in the reference model)
            n_out = 0;
        end
    endtask

    task run_program;
        begin
            resetn = 1;
            waited = 0;
            while (!done && !trap && waited < 400000) begin tick; waited = waited + 1; end
            check("done", 1, done);
            check("trap", 0, trap);
            repeat (2) tick;
        end
    endtask

    task check_count(input integer n);
        check("out_count", n, n_out);
    endtask

    task check_out(input integer k, input [31:0] v);
        check("out_data", v, got[k]);
    endtask

"""
    footer = ["    initial begin", "        sel = 0;", '        if (!$value$plusargs("TEST=%s", sel)) sel = 0;',
              "        resetn = 0; n_out = 0;", "        tick;"]
    footer += [f'        if (should_run("{n}")) test_{n};' for n in names]
    footer += ["        if (ran == 0) begin", '            $display("TESTS FAILED: no test named %0s", sel);',
               "            $fatal(1);", "        end else if (failures == 0) begin", '            $display("ALL TESTS PASSED");',
               "            $finish;", "        end else begin", '            $display("TESTS FAILED: %0d", failures);',
               "            $fatal(1);", "        end", "    end", "endmodule", ""]
    return head + bookkeeping + body + "\n".join(tasks) + "\n".join(footer), names


def main() -> None:
    visible, vnames = testbench("rv32_soc_tb", VISIBLE, "Self-checking testbench for rv32_soc.")
    hidden, hnames = testbench("rv32_soc_hidden_tb", HIDDEN,
                               "HIDDEN regression testbench for rv32_soc (never shown to the agent).")
    (ROOT / "designs" / "rv32_soc" / "tb" / "rv32_soc_tb.v").write_text(visible)
    (ROOT / "flowmedic" / "hidden_tb" / "rv32_soc_hidden_tb.v").write_text(hidden)
    print("visible tests:", vnames)
    print("hidden tests:", hnames)


if __name__ == "__main__":
    main()
