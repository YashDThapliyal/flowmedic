"""Per-design flow configuration (phase 11.4): what the checks run on, kept apart from the RTL.

    designs/<name>/flow/filelist.f    RTL files in read order (one per line, # comments)
    designs/<name>/flow/params.yaml   top, clock, reset, params (top-level overrides), defines
    designs/<name>/flow/synth.ys      the Yosys script the synth check runs

Without a flow/ folder everything falls back to design.yaml, which keeps old run copies working.
Lint, sim, and the hidden suites apply `defines` (-D) and `params` (Verilator -G; in
simulation a generated defparam on the testbench's `dut` instance). `sanity_problems` checks
that the config is consistent with the RTL and the testbench; the lint check reports those
problems as "flow config: ..." failures.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

FLOW_DIR = "flow"
FILELIST = "flow/filelist.f"
PARAMS = "flow/params.yaml"
SYNTH = "flow/synth.ys"


@dataclass(frozen=True)
class FlowConfig:
    files: tuple[str, ...]
    top: str
    clock: str = "clk"
    reset: str = "rst"
    params: dict = field(default_factory=dict)
    defines: dict = field(default_factory=dict)
    synth_script: str | None = None        # path relative to the design folder
    from_flow_dir: bool = False


def load_flow(design_dir: Path, spec) -> FlowConfig:
    d = Path(design_dir)
    if not (d / FLOW_DIR).is_dir():
        return FlowConfig(files=tuple(spec.rtl), top=spec.top)
    files = tuple(spec.rtl)
    if (d / FILELIST).exists():
        files = tuple(line.split("#")[0].strip() for line in (d / FILELIST).read_text().splitlines()
                      if line.split("#")[0].strip())
    cfg = yaml.safe_load((d / PARAMS).read_text()) if (d / PARAMS).exists() else {}
    cfg = cfg or {}
    return FlowConfig(
        files=files,
        top=str(cfg.get("top", spec.top)),
        clock=str(cfg.get("clock") or ""),
        reset=str(cfg.get("reset") or ""),
        params={str(k): str(v) for k, v in (cfg.get("params") or {}).items()},
        defines={str(k): str(v) for k, v in (cfg.get("defines") or {}).items()},
        synth_script=SYNTH if (d / SYNTH).exists() else None,
        from_flow_dir=True,
    )


def define_args(cfg: FlowConfig) -> list[str]:
    return [f"-D{k}={v}" if v != "" else f"-D{k}" for k, v in cfg.defines.items()]


def verilator_param_args(cfg: FlowConfig) -> list[str]:
    return [f"-G{k}={v}" for k, v in cfg.params.items()]


def dut_instance(tb_text: str) -> tuple[str, str] | None:
    """(module, instance) of the design under test in a testbench (the instance named dut)."""
    m = re.search(r"\b([A-Za-z_]\w*)\s*(?:#\s*\((?:[^()]|\([^()]*\))*\))?\s+(dut)\s*\(", tb_text)
    return (m.group(1), m.group(2)) if m else None


def defparam_source(cfg: FlowConfig, tb_top: str, instance: str = "dut") -> str | None:
    """A root module that applies params.yaml overrides in simulation (None if there are none)."""
    if not cfg.params:
        return None
    lines = ["module flowmedic_params;"]
    lines += [f"    defparam {tb_top}.{instance}.{k} = {v};" for k, v in cfg.params.items()]
    lines.append("endmodule")
    return "\n".join(lines) + "\n"


def _module_header(text: str, module: str) -> str | None:
    m = re.search(rf"\bmodule\s+{re.escape(module)}\b(.*?)\);", text, re.DOTALL)
    return m.group(1) if m else None


def sanity_problems(design_dir: Path, cfg: FlowConfig, spec) -> list[str]:
    """Consistency checks between the flow config, the RTL, and the testbench."""
    d = Path(design_dir)
    if not cfg.from_flow_dir:
        return []
    problems = []
    for f in cfg.files:
        if not (d / f).is_file():
            problems.append(f"filelist names {f}, which does not exist")
    texts = {f: (d / f).read_text(errors="replace") for f in cfg.files if (d / f).is_file()}
    header = next((h for h in (_module_header(t, cfg.top) for t in texts.values()) if h is not None), None)
    if header is None:
        problems.append(f"top module {cfg.top!r} is not defined in any file of the filelist")
    else:
        clean = re.sub(r"//[^\n]*", "", header)
        ports = set(re.findall(r"\b([A-Za-z_]\w*)\s*(?:,|$)", clean, re.MULTILINE))
        for role, name in (("clock", cfg.clock), ("reset", cfg.reset)):
            if name and name not in ports:   # "" = none (combinational design)
                problems.append(f"{role} {name!r} is not a port of top module {cfg.top}")
    for tb in spec.tb:
        found = dut_instance((d / tb).read_text(errors="replace")) if (d / tb).is_file() else None
        if found and found[0] != cfg.top:
            problems.append(f"top is {cfg.top!r} but the testbench {tb} instantiates {found[0]!r} as dut")
    if cfg.synth_script:
        script = (d / cfg.synth_script).read_text(errors="replace")
        tops = set(re.findall(r"-top\s+([A-Za-z_]\w*)", script))
        if tops and tops != {cfg.top}:
            problems.append(f"{cfg.synth_script} targets top {sorted(tops)} but the flow top is {cfg.top!r}")
    return problems
