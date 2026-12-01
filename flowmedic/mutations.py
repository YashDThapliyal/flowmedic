"""Mutation operators: realistic one-place bugs in Verilog RTL.

Each operator scans the lines of one RTL file and returns every place it could apply as a
`Mutation` (replace lines[start:end] with `new`). Matching only looks at code, never at
`//` comments. Which candidates become benchmark cases is decided in `inject.py`.

Categories:
- lint:  width change, misspelled signal, missing end/endcase
- logic: comparison and equality operators, +1/-1, off-by-one constants, reset values,
         inverted if-conditions, swapped case branches, swapped `-` operands,
         blocking `=` in a clocked block
- synth: removed default assignment (latch), second driver (extra always block or a
         leftover tie-off assign), combinational loop
"""
from __future__ import annotations

import re
from dataclasses import dataclass

IDENT = re.compile(r"\b[A-Za-z_]\w*\b")
KEYWORDS = {
    "module", "endmodule", "input", "output", "inout", "wire", "reg", "integer", "signed",
    "parameter", "localparam", "assign", "always", "posedge", "negedge", "begin", "end",
    "if", "else", "case", "endcase", "default", "or", "and", "not",
}
DECL_START = re.compile(r"^\s*(input|output|inout|reg|wire|integer)\b")


@dataclass(frozen=True)
class Mutation:
    operator: str
    category: str              # "lint" | "logic" | "synth"
    file: str                  # path relative to the design folder, e.g. "rtl/fifo.v"
    start: int                 # 0-based index of the first replaced line
    end: int                   # exclusive
    new: tuple[str, ...]       # replacement lines (empty tuple = delete)
    description: str

    def apply(self, lines: list[str]) -> list[str]:
        return lines[: self.start] + list(self.new) + lines[self.end:]

    @property
    def line(self) -> int:
        """1-based line of the change (same number in the original and the mutated file)."""
        return self.start + 1

    def original_snippet(self, lines: list[str]) -> str:
        return "\n".join(lines[self.start: self.end])

    def mutated_snippet(self) -> str:
        return "\n".join(self.new)


# ---------------------------------------------------------------- parsing helpers

def code_of(line: str) -> str:
    """The part of a line before a `//` comment."""
    return line.split("//", 1)[0]


def _with_code(line: str, new_code: str) -> str:
    """Replace the code part of a line, keeping its comment."""
    code = code_of(line)
    return new_code + line[len(code):]


def has_comparison(code: str) -> bool:
    """True if the code compares values (`<=` outside parentheses is an assignment, not a comparison)."""
    if re.search(r"==|!=", code):
        return True
    depth = paren_depths(code)
    return any(depth[m.start()] > 0 for m in re.finditer(r"(?<![<>])[<>]=?(?![<>])", code))


def paren_depths(code: str) -> list[int]:
    depth, out = 0, []
    for ch in code:
        if ch == "(":
            depth += 1
        out.append(depth)
        if ch == ")":
            depth -= 1
    return out


def block_end(lines: list[str], start: int) -> int:
    """Index of the line that closes the begin/end block opened on or after `start`."""
    depth, opened = 0, False
    for i in range(start, len(lines)):
        code = code_of(lines[i])
        depth += len(re.findall(r"\bbegin\b", code))
        if re.search(r"\bbegin\b", code):
            opened = True
        depth -= len(re.findall(r"\bend\b", code))
        if opened and depth <= 0:
            return i
        if not opened and i > start and code.strip().endswith(";"):
            return i
    return len(lines) - 1


@dataclass(frozen=True)
class Regions:
    comb: list[tuple[int, int]]     # always @(*) blocks (inclusive line ranges)
    seq: list[tuple[int, int]]      # always @(posedge ...) blocks
    reset: list[tuple[int, int]]    # the `if (rst)` branch inside clocked blocks
    decl: set[int]                  # declaration lines
    signals: set[str]               # declared signal names
    const_groups: list[list[str]]   # names declared together in one localparam statement


def analyze(lines: list[str]) -> Regions:
    comb, seq, reset, decl = [], [], [], set()
    signals: set[str] = set()
    groups: list[list[str]] = []
    in_ports = False
    i = 0
    while i < len(lines):
        code = code_of(lines[i])
        if re.match(r"^\s*module\b", code):
            in_ports = True
        if in_ports and code.strip().startswith(");"):
            in_ports = False
        if DECL_START.match(code):
            decl.add(i)
            signals |= _declared_names(code)
        if re.match(r"^\s*localparam\b", code):
            j, text = i, ""
            while j < len(lines):
                text += code_of(lines[j]) + " "
                decl.add(j)
                if ";" in code_of(lines[j]):
                    break
                j += 1
            names = re.findall(r"\b([A-Z_][A-Z0-9_]*)\s*=", text)
            if len(names) > 1:
                groups.append(names)
        if re.search(r"always\s*@\s*\(\s*\*\s*\)", code):
            comb.append((i, block_end(lines, i)))
        elif re.search(r"always\s*@\s*\(\s*posedge", code):
            end = block_end(lines, i)
            seq.append((i, end))
            for k in range(i, end + 1):
                if re.search(r"\bif\s*\(\s*!?\s*rst\w*\s*\)", code_of(lines[k])):
                    stop = k + 1
                    while stop <= end and not re.match(r"^\s*end\b", code_of(lines[stop])):
                        stop += 1
                    reset.append((k + 1, stop - 1))
                    break
        i += 1
    return Regions(comb, seq, reset, decl, signals, groups)


def _declared_names(code: str) -> set[str]:
    body = re.sub(r"\[[^\]]*\]", " ", code)
    body = re.sub(r"=[^,;]*", " ", body)
    names = set()
    for part in body.split(","):
        words = [w for w in IDENT.findall(part) if w not in KEYWORDS]
        if words:
            names.add(words[0])
    return names


def _in(ranges: list[tuple[int, int]], i: int) -> bool:
    return any(a <= i <= b for a, b in ranges)


def _body_lines(lines: list[str], r: Regions) -> list[int]:
    """Code lines that are not declarations or comment-only lines."""
    return [i for i, l in enumerate(lines) if i not in r.decl and code_of(l).strip()]


def _sub_at(line: str, start: int, end: int, text: str) -> str:
    return line[:start] + text + line[end:]


# ---------------------------------------------------------------- lint operators

def op_width_change(lines, r, file):
    out = []
    for i in sorted(r.decl):
        code = code_of(lines[i])
        if not DECL_START.match(code):
            continue
        for m in re.finditer(r"\[(\d+):0\]", code):
            n = int(m.group(1))
            if n >= 1:
                new = _sub_at(lines[i], m.start(), m.end(), f"[{n - 1}:0]")
                out.append(Mutation("width_change", "lint", file, i, i + 1, (new,),
                                    f"declared width [{n}:0] shrunk to [{n - 1}:0]"))
        for m in re.finditer(r"\[(\w+)\s*-\s*1:0\]", code):
            new = _sub_at(lines[i], m.start(), m.end(), f"[{m.group(1)}-2:0]")
            out.append(Mutation("width_change", "lint", file, i, i + 1, (new,),
                                f"declared width [{m.group(1)}-1:0] shrunk to [{m.group(1)}-2:0]"))
    return out


def _typo(name: str) -> str | None:
    """Swap two adjacent letters in the middle of a name (count -> cuont)."""
    for k in range(1, len(name) - 2):
        a, b = name[k], name[k + 1]
        if a != b and a.isalpha() and b.isalpha():
            return name[:k] + b + a + name[k + 2:]
    return None


def op_misspell_signal(lines, r, file):
    out = []
    for i in _body_lines(lines, r):
        code = code_of(lines[i])
        seen = set()
        for m in IDENT.finditer(code):
            name = m.group(0)
            if name not in r.signals or name in seen or len(name) < 3:
                continue
            seen.add(name)
            typo = _typo(name)
            if typo and typo not in r.signals:
                new = _sub_at(lines[i], m.start(), m.end(), typo)
                out.append(Mutation("misspell_signal", "lint", file, i, i + 1, (new,),
                                    f"signal {name} misspelled as {typo}"))
    return out


def op_remove_end(lines, r, file):
    out = []
    for i, l in enumerate(lines):
        word = code_of(l).strip()
        if word in ("end", "endcase"):
            out.append(Mutation("remove_end", "lint", file, i, i + 1, (), f"missing `{word}`"))
    return out


# ---------------------------------------------------------------- logic operators

COMPARE_SWAP = {"<": "<=", "<=": "<", ">": ">=", ">=": ">"}


def op_compare(lines, r, file):
    out = []
    for i in _body_lines(lines, r):
        code = code_of(lines[i])
        depth = paren_depths(code)
        for m in re.finditer(r"(?<![<>=!])(<=|>=|<|>)(?![<>=])", code):
            if depth[m.start()] == 0:
                continue  # `<=` outside parentheses is a non-blocking assignment
            op = m.group(1)
            new = _sub_at(lines[i], m.start(), m.end(), COMPARE_SWAP[op])
            out.append(Mutation("compare_op", "logic", file, i, i + 1, (new,),
                                f"comparison `{op}` changed to `{COMPARE_SWAP[op]}`"))
    return out


def op_equality(lines, r, file):
    out = []
    for i in _body_lines(lines, r):
        code = code_of(lines[i])
        for m in re.finditer(r"(?<![=!<>])(==|!=)(?!=)", code):
            op = m.group(1)
            swapped = "!=" if op == "==" else "=="
            new = _sub_at(lines[i], m.start(), m.end(), swapped)
            out.append(Mutation("equality_op", "logic", file, i, i + 1, (new,),
                                f"`{op}` changed to `{swapped}`"))
    return out


def op_inc_dec(lines, r, file):
    out = []
    for i in _body_lines(lines, r):
        code = code_of(lines[i])
        for m in re.finditer(r"([+-])\s*1'b1", code):
            flip = "-" if m.group(1) == "+" else "+"
            new = _sub_at(lines[i], m.start(), m.start() + 1, flip)
            out.append(Mutation("inc_dec", "logic", file, i, i + 1, (new,),
                                f"`{m.group(1)} 1` changed to `{flip} 1`"))
    return out


def op_off_by_one(lines, r, file):
    out = []
    for i, l in enumerate(lines):
        code = code_of(l)
        if not code.strip():
            continue
        # Sized constants in comparisons: bit_idx == 3'd7 -> 3'd6 / 3'd8 (if it fits).
        if i not in r.decl and has_comparison(code):
            for m in re.finditer(r"(\d+)'d(\d+)", code):
                width, value = int(m.group(1)), int(m.group(2))
                for v in (value - 1, value + 1):
                    if 0 <= v < 2 ** width:
                        new = _sub_at(l, m.start(), m.end(), f"{width}'d{v}")
                        out.append(Mutation("off_by_one", "logic", file, i, i + 1, (new,),
                                            f"constant {width}'d{value} changed to {width}'d{v}"))
            # count == DEPTH_V -> count == DEPTH_V - 1'b1
            for m in re.finditer(r"(==\s*)([A-Z][A-Z0-9_]*)\b", code):
                new = _sub_at(l, m.end(), m.end(), " - 1'b1")
                out.append(Mutation("off_by_one", "logic", file, i, i + 1, (new,),
                                    f"compared against {m.group(2)} - 1 instead of {m.group(2)}"))
        # localparam LAST = N - 1  ->  N
        if re.match(r"^\s*localparam\b", code):
            for m in re.finditer(r"([A-Za-z_]\w*)\s*-\s*1\b(?!')", code):
                new = _sub_at(l, m.start(), m.end(), m.group(1))
                out.append(Mutation("off_by_one", "logic", file, i, i + 1, (new,),
                                    f"`{m.group(0)}` changed to `{m.group(1)}`"))
    return out


RESET_FLIPS = [
    (re.compile(r"1'b0"), "1'b1"), (re.compile(r"1'b1"), "1'b0"),
    (re.compile(r"\{(\w+)\{1'b0\}\}"), r"{\1{1'b1}}"),
    (re.compile(r"(\d+)'d0\b"), r"\1'd1"),
]


def op_reset_value(lines, r, file):
    out = []
    for a, b in r.reset:
        for i in range(a, b + 1):
            code = code_of(lines[i])
            m = re.match(r"^(\s*\w+(?:\[[^\]]*\])?\s*<=\s*)([^;]+);", code)
            if not m:
                continue
            rhs = m.group(2).strip()
            new_rhs = None
            for rx, repl in RESET_FLIPS:
                if rx.fullmatch(rhs):
                    new_rhs = rx.sub(repl, rhs)
                    break
            if new_rhs is None:
                for group in r.const_groups:
                    if rhs in group:
                        new_rhs = group[(group.index(rhs) + 1) % len(group)]
            if new_rhs and new_rhs != rhs:
                new = _with_code(lines[i], m.group(1) + new_rhs + ";" + code[m.end():])
                out.append(Mutation("reset_value", "logic", file, i, i + 1, (new,),
                                    f"reset value {rhs} changed to {new_rhs}"))
    return out


def _matching_paren(code: str, open_idx: int) -> int:
    depth = 0
    for k in range(open_idx, len(code)):
        if code[k] == "(":
            depth += 1
        elif code[k] == ")":
            depth -= 1
            if depth == 0:
                return k
    return -1


def op_invert_condition(lines, r, file):
    out = []
    for i in _body_lines(lines, r):
        code = code_of(lines[i])
        for m in re.finditer(r"\bif\s*\(", code):
            open_idx = m.end() - 1
            close = _matching_paren(code, open_idx)
            if close < 0:
                continue
            cond = code[open_idx + 1: close].strip()
            if re.fullmatch(r"!\s*\w+", cond):
                inverted = cond.lstrip("!").strip()
            elif re.fullmatch(r"\w+", cond):
                inverted = "!" + cond
            else:
                inverted = f"!({cond})"
            new = _sub_at(lines[i], open_idx + 1, close, inverted)
            out.append(Mutation("invert_condition", "logic", file, i, i + 1, (new,),
                                f"condition `{cond}` inverted"))
    return out


CASE_ITEM = re.compile(r"^(\s*)([A-Za-z_0-9']+)(\s*:\s*)(\S.*;)\s*$")


def op_swap_case_branches(lines, r, file):
    out = []
    for i in range(len(lines) - 1):
        a, b = CASE_ITEM.match(code_of(lines[i])), CASE_ITEM.match(code_of(lines[i + 1]))
        if not a or not b or "default" in (a.group(2), b.group(2)):
            continue
        if a.group(4).strip() == b.group(4).strip():
            continue
        new_a = _with_code(lines[i], a.group(1) + a.group(2) + a.group(3) + b.group(4))
        new_b = _with_code(lines[i + 1], b.group(1) + b.group(2) + b.group(3) + a.group(4))
        out.append(Mutation("swap_case_branches", "logic", file, i, i + 2, (new_a, new_b),
                            f"case branches {a.group(2)} and {b.group(2)} swapped"))
    return out


OPERAND = r"(\{[^{}]*\}|\b[a-z_]\w*\b)"


def op_swap_operands(lines, r, file):
    out = []
    for i in _body_lines(lines, r):
        code = code_of(lines[i])
        for m in re.finditer(OPERAND + r"\s*-\s*" + OPERAND, code):
            x, y = m.group(1), m.group(2)
            new = _sub_at(lines[i], m.start(), m.end(), f"{y} - {x}")
            out.append(Mutation("swap_operands", "logic", file, i, i + 1, (new,),
                                f"operands of `{x} - {y}` swapped"))
    return out


def op_blocking_assign(lines, r, file):
    out = []
    for a, b in r.seq:
        for i in range(a + 1, b):
            code = code_of(lines[i])
            depth = paren_depths(code)
            for m in re.finditer(r"<=", code):
                if depth[m.start()] == 0:
                    new = _sub_at(lines[i], m.start(), m.end(), "=")
                    target = code[: m.start()].split()[-1] if code[: m.start()].split() else "?"
                    out.append(Mutation("blocking_assign", "logic", file, i, i + 1, (new,),
                                        f"blocking `=` instead of `<=` for {target} in a clocked block"))
                    break
    return out


# ---------------------------------------------------------------- synth operators

def op_remove_default(lines, r, file):
    out = []
    for a, b in r.comb:
        first_case = next((i for i in range(a, b + 1) if re.search(r"\bcase\b", code_of(lines[i]))), b)
        for i in range(a + 1, b):
            code = code_of(lines[i]).strip()
            if i < first_case and re.fullmatch(r"\w+\s*=\s*[^;]+;", code):
                out.append(Mutation("remove_default", "synth", file, i, i + 1, (),
                                    f"default assignment `{code}` removed from combinational block"))
            elif code.startswith("default:"):
                out.append(Mutation("remove_default", "synth", file, i, i + 1, (),
                                    "default branch removed from combinational case"))
    return out


def op_second_driver(lines, r, file):
    """A reset split into its own clocked block, so the register has two drivers."""
    out = []
    for a, b in r.reset:
        block_close = next((e for s_, e in r.seq if s_ <= a <= e), None)
        if block_close is None:
            continue
        clock = re.search(r"posedge\s+(\w+)", code_of(lines[next(s_ for s_, e in r.seq if s_ <= a <= e)]))
        reset = re.search(r"\bif\s*\(\s*(!?\s*\w+)\s*\)", code_of(lines[a - 1]))
        if not clock or not reset:
            continue
        for i in range(a, b + 1):
            m = re.match(r"^\s*(\w+)\s*<=\s*([^;]+);", code_of(lines[i]))
            if not m:
                continue
            sig, value = m.group(1), m.group(2).strip()
            block = (
                "",
                f"    always @(posedge {clock.group(1)}) begin",
                f"        if ({reset.group(1)}) {sig} <= {value};",
                "    end",
            )
            pos = block_close + 1
            out.append(Mutation("second_driver", "synth", file, pos, pos, block,
                                f"{sig} driven from a second always block"))
    return out


def op_leftover_tieoff(lines, r, file):
    """A bring-up tie-off (`assign out = '0;`) left in after the real logic was written."""
    out = []
    for i, l in enumerate(lines):
        m = re.match(r"^(\s*)assign\s+(\w+)\s*=", code_of(l))
        if m:
            sig = m.group(2)
            out.append(Mutation("leftover_tieoff", "synth", file, i + 1, i + 1,
                                (f"{m.group(1)}assign {sig} = '0;",),
                                f"{sig} has a second driver: a leftover tie-off"))
    return out


def op_comb_loop(lines, r, file):
    out = []
    for i in _body_lines(lines, r):
        code = code_of(lines[i])
        m = re.match(r"^(\s*(?:assign\s+)?)(\w+)(\s*=\s*)([^;=][^;]*);", code)
        if not m or "<=" in code:
            continue
        in_comb = _in(r.comb, i)
        if not (code.strip().startswith("assign") or in_comb):
            continue
        target, rhs = m.group(2), m.group(4)
        for ident in IDENT.finditer(rhs):
            name = ident.group(0)
            if name in r.signals and name != target:
                new_rhs = rhs[: ident.start()] + target + rhs[ident.end():]
                new = _with_code(lines[i], m.group(1) + target + m.group(3) + new_rhs + ";" + code[m.end():])
                out.append(Mutation("comb_loop", "synth", file, i, i + 1, (new,),
                                    f"{target} uses itself instead of {name} (combinational loop)"))
                break
    return out


OPERATORS = {
    "lint": [op_width_change, op_misspell_signal, op_remove_end],
    "logic": [op_compare, op_equality, op_inc_dec, op_off_by_one, op_reset_value,
              op_invert_condition, op_swap_case_branches, op_swap_operands, op_blocking_assign],
    "synth": [op_remove_default, op_second_driver, op_leftover_tieoff, op_comb_loop],
}


def candidates(text: str, file: str) -> dict[str, list[Mutation]]:
    """All candidate mutations for one RTL file, grouped by operator name."""
    lines = text.splitlines()
    regions = analyze(lines)
    found: dict[str, list[Mutation]] = {}
    for ops in OPERATORS.values():
        for op in ops:
            for mut in op(lines, regions, file):
                found.setdefault(mut.operator, []).append(mut)
    return found
