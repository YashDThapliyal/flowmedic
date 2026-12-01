"""Create designs/<name>/flow/ (filelist.f, params.yaml, synth.ys) from each design.yaml.

    python scripts/make_flow.py           # only designs without a flow/ folder
    python scripts/make_flow.py --force   # rewrite all

Per-design extras (defines, params) are listed in EXTRAS below.
"""
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
EXTRAS = {
    "stream_pipe": {"params": {"FIFO_DEPTH": 4}, "defines": {"SP_LAST_OP": 5}},
}


def ports(text: str, top: str) -> set[str]:
    m = re.search(rf"\bmodule\s+{top}\b(.*?)\);", text, re.DOTALL)
    header = re.sub(r"//[^\n]*", "", m.group(1)) if m else ""
    return set(re.findall(r"\b([A-Za-z_]\w*)\s*(?:,|$)", header, re.MULTILINE))


def make(design: Path, force: bool) -> None:
    flow = design / "flow"
    if flow.exists() and not force:
        return
    spec = yaml.safe_load((design / "design.yaml").read_text())
    rtl, top = spec["rtl"], spec["top"]
    names = set().union(*(ports((design / f).read_text(), top) for f in rtl))
    clock = "clk" if "clk" in names else ""
    reset = next((r for r in ("rst", "resetn", "rst_n") if r in names), "")
    extra = EXTRAS.get(design.name, {})
    flow.mkdir(exist_ok=True)
    (flow / "filelist.f").write_text("# RTL files in read order\n" + "\n".join(rtl) + "\n")
    params = {"top": top, "clock": clock, "reset": reset,
              "params": extra.get("params", {}), "defines": extra.get("defines", {})}
    (flow / "params.yaml").write_text("# Build configuration read by the checks (see flowmedic/flow.py)\n"
                                      + yaml.safe_dump(params, sort_keys=False))
    defs = " ".join(f"-D{k}={v}" for k, v in extra.get("defines", {}).items())
    chparams = "".join(f"chparam -set {k} {v} {top}\n" for k, v in extra.get("params", {}).items())
    (flow / "synth.ys").write_text(
        "# Yosys synthesis script for the synth check\n"
        + f"read_verilog -sv {defs + ' ' if defs else ''}{' '.join(rtl)}\n"
        + chparams
        + f"hierarchy -check -top {top}\nproc\ncheck -assert\nsynth -top {top}\ncheck -assert\nstat\n")


if __name__ == "__main__":
    for d in sorted((ROOT / "designs").iterdir()):
        if (d / "design.yaml").exists():
            make(d, "--force" in sys.argv)
            print(d.name, "ok")
