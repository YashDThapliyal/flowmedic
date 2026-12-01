"""Design knowledge graph (phase 9): "what drives this signal?" across the module hierarchy.

How it is built
1. Yosys (in the container) reads the case's *own* RTL in flow/filelist.f order, with the
   defines and parameter overrides from flow/params.yaml, then `hierarchy -check`, `proc`,
   `opt_clean`, and writes two JSON netlists: one hierarchical (module types per instance)
   and one flattened (every net gets a hierarchical name such as `u_cpu.reg_pc`).
   If the RTL does not parse, there is no graph. We never fall back to the clean design,
   because that would leak the fix.
2. `build_model` turns the flattened netlist into a small signal-level model:
   - one Signal per named net (`rv32_soc.u_cpu.reg_pc`), with width, kind
     (input/output/inout/reg/wire/memory), module, source file:line, and aliases (other names
     for the same wires, which is what a port connection is after flattening);
   - DRIVES edges driver -> target. Yosys' unnamed internal nets (`$procmux$..`) are
     walked through, so an edge means "this named signal feeds that one through logic",
     and it records the cells on the way (type and source line).
   Memories (e.g. PicoRV32's register file) become a Signal of kind `memory`.
3. A backend stores the model and answers the queries. `NetworkXGraph` keeps it in memory;
   `Neo4jGraph` loads it into Neo4j (one namespace per design version). Both share the
   query logic in `DesignGraph`, so they give the same answers (tested).

Queries: drivers_of(signal, depth), fanout_of(signal, depth), modules_using(signal),
describe(signal). Signal names may be hierarchical with or without the top prefix
(`rv32_soc.u_cpu.reg_pc` or `u_cpu.reg_pc`), or a bare name when it is unique.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from flowmedic.config import ROOT, RUNS_DIR
from flowmedic.docker import run_in_container, to_container_path

CLOCK_PORTS = {"CLK", "WR_CLK", "RD_CLK"}       # clocks are not data dependencies
MAX_CELLS_PER_EDGE = 4
GENBLK = re.compile(r"genblk\d+\.")
YOSYS_TIMEOUT = 300
MODEL_VERSION = "5"     # bump when build_model changes, so cached models are rebuilt


class GraphUnavailable(Exception):
    """The design graph cannot be built for this design (e.g. the RTL does not parse)."""


@dataclass(frozen=True)
class SignalInfo:
    name: str                 # full hierarchical name, top prefix included
    width: int
    kind: str                 # input | output | inout | reg | latch | wire | memory
    module: str               # module type the signal is declared in
    instance: str             # instance path of that module ("" = top)
    src: str                  # file:line, or ""
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Edge:
    driver: str
    target: str
    cells: tuple[str, ...]    # "type@file:line" of the logic between them (at most MAX_CELLS_PER_EDGE)


@dataclass
class DesignModel:
    top: str
    signals: dict[str, SignalInfo] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    instances: dict[str, str] = field(default_factory=dict)     # instance path -> module type ("" = top)

    def to_json(self) -> str:
        return json.dumps({"top": self.top, "instances": self.instances,
                           "signals": [asdict(s) for s in self.signals.values()],
                           "edges": [asdict(e) for e in self.edges]})

    @classmethod
    def from_json(cls, text: str) -> "DesignModel":
        d = json.loads(text)
        sigs = {s["name"]: SignalInfo(**{**s, "aliases": tuple(s["aliases"])}) for s in d["signals"]}
        edges = [Edge(e["driver"], e["target"], tuple(e["cells"])) for e in d["edges"]]
        return cls(d["top"], sigs, edges, d["instances"])


# ---------------------------------------------------------------- extraction (Yosys)

def design_key(workdir: Path) -> str:
    """Hash of everything that defines the design: RTL and flow files."""
    from flowmedic.checks import load_design
    spec = load_design(workdir)
    parts = [f"{f}\n{(workdir / f).read_text(errors='replace')}" for f in spec.rtl if (workdir / f).is_file()]
    flow = workdir / "flow"
    if flow.is_dir():
        parts += [f"{p.name}\n{p.read_text(errors='replace')}" for p in sorted(flow.iterdir()) if p.is_file()]
    return hashlib.sha256("\0".join([MODEL_VERSION, *parts]).encode()).hexdigest()[:16]


def _cache_dir(workdir: Path) -> Path:
    if workdir.name == "work":
        return workdir.parent / "graph"                                  # runs/<run_id>/graph
    return RUNS_DIR / "_graph" / workdir.resolve().relative_to(ROOT).as_posix().replace("/", "__")


def yosys_script(cfg, hier_json: str, flat_json: str, include_dirs: tuple[str, ...] = ()) -> str:
    defines = " ".join([*(f"-I{d}" for d in include_dirs),
                        *(f"-D{k}={v}" if v != "" else f"-D{k}" for k, v in cfg.defines.items())])
    chparams = " ".join(f"-chparam {k} {v}" for k, v in cfg.params.items())
    files = " ".join(cfg.files)
    return (f"read_verilog -sv {defines} {files}; hierarchy -check -top {cfg.top} {chparams}; "
            f"proc; opt_clean; write_json {hier_json}; flatten; opt_clean; write_json {flat_json}")


def extract(workdir: str | Path) -> DesignModel:
    """Build (or load from cache) the signal model of the design in workdir."""
    from flowmedic.checks import load_design
    from flowmedic.flow import load_flow
    workdir = Path(workdir).resolve()
    key = design_key(workdir)
    out = _cache_dir(workdir)
    model_file = out / f"{key}.model.json"
    if model_file.exists():
        return DesignModel.from_json(model_file.read_text())
    failed = out / f"{key}.failed.txt"
    if failed.exists():
        raise GraphUnavailable(failed.read_text())
    out.mkdir(parents=True, exist_ok=True)
    spec = load_design(workdir)
    cfg = load_flow(workdir, spec)
    hier, flat = out / f"{key}.hier.json", out / f"{key}.flat.json"
    script = yosys_script(cfg, to_container_path(hier.relative_to(ROOT)), to_container_path(flat.relative_to(ROOT)),
                          spec.include_dirs)
    res = run_in_container(["yosys", "-q", "-p", script], cwd=workdir.relative_to(ROOT).as_posix(),
                           timeout=YOSYS_TIMEOUT)
    if not res.ok or not flat.exists():
        errors = [ln for ln in (res.stdout + res.stderr).splitlines() if "ERROR" in ln][:3]
        if not errors:      # a timeout or tool problem, not the design: report it, but don't cache it
            raise GraphUnavailable("graph unavailable: Yosys did not finish "
                                   f"({(res.stdout + res.stderr).strip()[-200:]}); use grep_design/read_file")
        msg = "graph unavailable: design does not parse, use grep_design/read_file. " + " | ".join(errors)
        failed.write_text(msg)
        raise GraphUnavailable(msg)
    model = build_model(json.loads(flat.read_text()), json.loads(hier.read_text()), cfg.top)
    model_file.write_text(model.to_json())
    hier.unlink(missing_ok=True)
    flat.unlink(missing_ok=True)
    return model


# ---------------------------------------------------------------- netlist -> model

def _module_type(cell_type: str) -> str:
    """`$paramod$<hash>\\picorv32` -> `picorv32`; `\\soc_io` -> `soc_io`."""
    return cell_type.split("\\")[-1].lstrip("\\")


def instance_map(hier: dict, top: str) -> dict[str, str]:
    """Instance path -> module type, for every instance below (and including) the top."""
    modules = hier["modules"]
    names = {_module_type(k): k for k in modules}
    out: dict[str, str] = {}

    def walk(path: str, mod_key: str) -> None:
        out[path] = _module_type(mod_key)
        for cname, cell in modules[mod_key]["cells"].items():
            child = cell["type"]
            if child in modules or _module_type(child) in names:
                walk(f"{path}.{cname}" if path else cname, child if child in modules else names[_module_type(child)])

    walk("", names.get(top, top))
    return out


def _src(attrs: dict, sites: frozenset = frozenset()) -> str:
    """Source location 'file:line' of a cell or net.

    After flatten Yosys joins locations with '|': the code itself plus the instantiation
    sites of the modules it was flattened out of ('rtl/top.v:28.7-38.6|rtl/cpu.v:176.13-176.19').
    Drop the instantiation sites (`sites`) and unknown '0.0-0.0' parts; keep the last one left.
    """
    parts = [p for p in (attrs or {}).get("src", "").split("|")
             if p and p not in sites and not re.search(r":0\.0-0\.0$", p)]
    m = re.match(r"([^:]+):(\d+)", parts[-1]) if parts else None
    return f"{m.group(1)}:{m.group(2)}" if m and m.group(2) != "0" else ""


def instance_sites(hier: dict) -> frozenset:
    """Raw src strings of every submodule instantiation."""
    mods = hier["modules"]
    return frozenset(c.get("attributes", {}).get("src", "") for m in mods.values()
                     for c in m["cells"].values() if c["type"] in mods or not c["type"].startswith("$"))


def _split_instance(local: str, instances: dict[str, str]) -> tuple[str, str]:
    """Longest instance path that prefixes a flattened net name -> (instance, local name)."""
    parts = local.split(".")
    for i in range(len(parts) - 1, 0, -1):
        inst = ".".join(parts[:i])
        if inst in instances:
            return inst, ".".join(parts[i:])
    return "", local


def build_model(flat: dict, hier: dict, top: str) -> DesignModel:
    mod = flat["modules"][next(k for k in flat["modules"] if _module_type(k) == top)]
    instances = instance_map(hier, top)
    hier_mods = {_module_type(k): v for k, v in hier["modules"].items()}
    sites = instance_sites(hier)

    def full(local: str) -> str:
        return f"{top}.{local}"

    # named nets and the bits they own; a bit can have several names (port connections)
    names_of_bit: dict = defaultdict(list)
    public = {}
    for name, net in mod["netnames"].items():
        if net.get("hide_name"):
            continue
        public[name] = net
        for b in net["bits"]:
            if isinstance(b, int):
                names_of_bit[b].append(name)

    # where each name lives, and whether it is a port of its module
    name_inst = {n: _split_instance(n, instances) for n in public}
    port_dir = {n: ((hier_mods.get(instances.get(inst, top), {}).get("ports") or {}).get(local) or {}).get("direction")
                for n, (inst, local) in name_inst.items()}

    def rep(b) -> str:
        """The name to report for a bit that has several (port connections). A driven bit is named
        inside the instance whose logic drives it (u_cpu.mem_addr, not the SoC's mem_addr); an
        undriven bit by the input port closest to the top (where its value comes from)."""
        names = names_of_bit[b]
        drv = drivers_of_bit.get(b)
        if drv:
            cands = [n for n in names if name_inst[n][0] == cell_inst[drv[0]]] or names
        else:
            cands = [n for n in names if port_dir[n] == "input"] or names
        return min(cands, key=lambda n: (n.count("."), len(n), n))

    # cells: which bits each drives and reads; memories are pseudo-bits "mem:<id>"
    drivers_of_bit: dict = defaultdict(list)
    cell_inputs: dict[str, list] = {}
    cell_label: dict[str, str] = {}
    reg_bits, latch_bits = set(), set()
    memories: dict[str, dict] = {}
    cell_inst: dict[str, str] = {}
    for cname, cell in mod["cells"].items():
        ctype = cell["type"]
        # flattened cells are named "$flatten\\u_cpu.$procdff$12"; top-level ones have no prefix
        # (nested: "$flatten\\u_cpu.\\genblk1.genblk1.pcpi_mul.$procdff$7")
        cell_inst[cname] = (cname[len("$flatten\\"):].split(".$")[0].replace("\\", "")
                            if cname.startswith("$flatten\\") else "")
        dirs, conns = cell.get("port_directions", {}), cell.get("connections", {})
        ins, outs = [], []
        for port, bits in conns.items():
            if port in CLOCK_PORTS:
                continue
            (outs if dirs.get(port) == "output" else ins).extend(b for b in bits if isinstance(b, int))
        memid = (cell.get("parameters") or {}).get("MEMID", "")
        if memid:
            mem = "mem:" + memid.lstrip("\\")
            memories.setdefault(mem, {"src": _src(cell.get("attributes"), sites), "width": 0})
            if ctype.startswith("$memwr") or ctype.startswith("$meminit"):
                outs.append(mem)
                memories[mem]["width"] = max(memories[mem]["width"], len(conns.get("DATA", [])))
            elif ctype.startswith("$memrd"):
                ins.append(mem)
        for b in outs:
            drivers_of_bit[b].append(cname)
        if "dff" in ctype:      # remember which instance the flip-flop lives in
            reg_bits.update((b, cell_inst[cname]) for b in outs if isinstance(b, int))
        if "dlatch" in ctype:
            latch_bits.update(b for b in outs if isinstance(b, int))
        cell_inputs[cname] = ins
        cell_label[cname] = f"{ctype}@{_src(cell.get('attributes'), sites)}"

    # Walk back from a bit through unnamed logic. Result: named signal -> the cells that read it
    # on the way (so an edge can say *where* the driver enters the logic).
    memo: dict = {}

    def feeders(b, visiting: set) -> dict[str, frozenset]:
        if b in memo:
            return memo[b]
        if b in visiting:
            return {}
        visiting.add(b)
        found: dict[str, set] = defaultdict(set)
        for c in drivers_of_bit.get(b, []):
            for ib in cell_inputs[c]:
                if isinstance(ib, str):                                   # a memory
                    found[ib].add(c)
                elif ib in names_of_bit:
                    found[rep(ib)].add(c)
                else:
                    for n, cs in feeders(ib, visiting).items():
                        found[n] |= cs
        visiting.discard(b)
        memo[b] = {n: frozenset(cs) for n, cs in found.items()}
        return memo[b]

    model = DesignModel(top=top, instances={(f"{top}.{p}" if p else top): t for p, t in instances.items()})

    def add_edges(target_full: str, bits: list) -> None:
        by_driver: dict[str, set] = defaultdict(set)
        for b in bits:
            if isinstance(b, int) and not drivers_of_bit.get(b) and full(rep(b)) != target_full:
                by_driver[rep(b)]       # same wire, no logic: a port connection or `assign a = b`
            for c in drivers_of_bit.get(b, []):
                for ib in cell_inputs[c]:
                    if isinstance(ib, str):
                        by_driver[ib].add(c)
                    elif ib in names_of_bit:
                        by_driver[rep(ib)].add(c)
                    else:
                        for n, cs in feeders(ib, set()).items():
                            by_driver[n] |= cs
        for drv, cells in sorted(by_driver.items()):
            drv_full = full(drv[4:] if drv.startswith("mem:") else drv)
            labels = sorted({cell_label[c] for c in cells}, key=_label_order)[:MAX_CELLS_PER_EDGE]
            model.edges.append(Edge(drv_full, target_full, tuple(labels)))

    for name, net in public.items():
        bits = [b for b in net["bits"] if isinstance(b, int)]
        inst, local = _split_instance(name, instances)
        mtype = instances.get(inst, top)
        if port_dir[name]:
            kind = port_dir[name]
        elif bits and all((b, inst) in reg_bits for b in bits):
            kind = "reg"
        elif bits and any(b in latch_bits for b in bits):
            kind = "latch"
        else:
            kind = "wire"
        aliases = sorted({full(n) for b in bits for n in names_of_bit[b] if n != name})
        model.signals[full(name)] = SignalInfo(full(name), len(net["bits"]), kind, mtype,
                                               f"{top}.{inst}" if inst else top,
                                               _src(net.get("attributes"), sites), tuple(aliases[:12]))
        add_edges(full(name), bits)
    for mem, info in memories.items():
        local = mem[4:]
        inst, _ = _split_instance(local, instances)
        model.signals[full(local)] = SignalInfo(full(local), info["width"], "memory", instances.get(inst, top),
                                                f"{top}.{inst}" if inst else top, info["src"])
        add_edges(full(local), [mem])
    return model


def _label_order(label: str) -> tuple:
    t, _, src = label.partition("@")
    m = re.search(r":(\d+)$", src)
    return (0 if src else 1, src.split(":")[0], int(m.group(1)) if m else 0, t)


# ---------------------------------------------------------------- query interface

class DesignGraph(ABC):
    """Backend-independent queries; a backend stores the model and answers 4 primitives."""

    backend = "abstract"

    @abstractmethod
    def build(self, model: DesignModel) -> None: ...

    @abstractmethod
    def names(self) -> list[str]: ...

    @abstractmethod
    def info(self, name: str) -> SignalInfo | None: ...

    @abstractmethod
    def in_edges(self, name: str) -> list[Edge]: ...

    @abstractmethod
    def out_edges(self, name: str) -> list[Edge]: ...

    @abstractmethod
    def modules_of(self, names: list[str]) -> list[tuple[str, str]]:
        """(instance path, module type) of the modules that contain these signals."""

    # -- shared logic
    top = ""

    def resolve(self, signal: str) -> str:
        """Exact name, name without the top prefix, or a unique suffix match (e.g. 'reg_pc')."""
        s = signal.strip().lstrip("\\")
        all_names = set(self.names())
        parts = s.split(".")
        if "dut" in parts[:-1]:     # a testbench path, as probe_signals prints it: tb.dut.u_fifo.count
            s = ".".join(parts[parts.index("dut") + 1:])
        for cand in (s, f"{self.top}.{s}"):
            if cand in all_names:
                return cand
        hits = [n for n in all_names if n.endswith("." + s)]
        if not hits:     # let 'u_cpu.pcpi_mul.rd' match 'u_cpu.genblk1.genblk1.pcpi_mul.rd'
            plain = GENBLK.sub("", s)
            hits = [n for n in all_names if GENBLK.sub("", n).endswith("." + plain)]
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise KeyError(f"no signal named {signal!r} in the design graph (use design names such as "
                           f"u_fifo.count or a bare unique name)")
        raise KeyError(f"{signal!r} is ambiguous; use one of: {', '.join(sorted(hits)[:10])}")

    def describe(self, signal: str) -> SignalInfo:
        return self.info(self.resolve(signal))

    def _walk(self, signal: str, depth: int, backward: bool) -> list[tuple[int, Edge]]:
        start = self.resolve(signal)
        seen, frontier, out = {start}, [start], []
        for level in range(1, max(1, depth) + 1):
            nxt = []
            for name in frontier:
                edges = self.in_edges(name) if backward else self._out_edges_with_aliases(name)
                for e in sorted(edges, key=lambda e: (e.driver, e.target, e.cells)):   # same order on every backend
                    other = e.driver if backward else e.target
                    out.append((level, e))
                    if other not in seen:
                        seen.add(other)
                        nxt.append(other)
            frontier = nxt
        return out

    def _out_edges_with_aliases(self, name: str) -> list[Edge]:
        """Readers of a signal under any of its names. A wire's readers are filed under one chosen
        name (e.g. the SoC's `resetn`), so fanout of `u_cpu.resetn` must look at its aliases too.
        (Drivers need no such step: every name of a wire gets its own driver edges.)"""
        info = self.info(name)
        names = [name, *(info.aliases if info else ())]
        seen, out = set(), []
        for n in names:
            for e in self.out_edges(n):
                if (e.driver, e.target, e.cells) not in seen:
                    seen.add((e.driver, e.target, e.cells))
                    out.append(e)
        return out

    def drivers_of(self, signal: str, depth: int = 2) -> list[tuple[int, Edge]]:
        return self._walk(signal, depth, backward=True)

    def fanout_of(self, signal: str, depth: int = 2) -> list[tuple[int, Edge]]:
        return self._walk(signal, depth, backward=False)

    def modules_using(self, signal: str) -> list[tuple[str, str]]:
        info = self.describe(signal)
        names = [info.name, *info.aliases]
        readers = {e.target for e in self._out_edges_with_aliases(info.name)}
        return self.modules_of(sorted(set(names) | readers))


class NetworkXGraph(DesignGraph):
    backend = "networkx"

    def __init__(self) -> None:
        import networkx as nx
        self.g = nx.MultiDiGraph()

    def build(self, model: DesignModel) -> None:
        self.top = model.top
        for path, mtype in model.instances.items():
            self.g.add_node(("module", path), type=mtype)
        for s in model.signals.values():
            self.g.add_node(("signal", s.name), info=s)
            self.g.add_edge(("module", s.instance), ("signal", s.name), rel="CONTAINS")
        for e in model.edges:
            self.g.add_edge(("signal", e.driver), ("signal", e.target), rel="DRIVES", edge=e)

    def names(self) -> list[str]:
        return [n[1] for n in self.g.nodes if n[0] == "signal"]

    def info(self, name: str) -> SignalInfo | None:
        node = self.g.nodes.get(("signal", name))
        return node.get("info") if node else None

    def in_edges(self, name: str) -> list[Edge]:
        return [d["edge"] for _, _, d in self.g.in_edges(("signal", name), data=True) if d["rel"] == "DRIVES"]

    def out_edges(self, name: str) -> list[Edge]:
        return [d["edge"] for _, _, d in self.g.out_edges(("signal", name), data=True) if d["rel"] == "DRIVES"]

    def modules_of(self, names: list[str]) -> list[tuple[str, str]]:
        out = set()
        for n in names:
            for m, _, d in self.g.in_edges(("signal", n), data=True):
                if d["rel"] == "CONTAINS":
                    out.add((m[1], self.g.nodes[m]["type"]))
        return sorted(out)


class Neo4jGraph(DesignGraph):
    """Same model in Neo4j. Nodes carry `graph` = design key, so many designs share one database:
    (:Module {graph, path, type})-[:CONTAINS]->(:Signal {graph, name, width, kind, ...})
    (:Signal)-[:DRIVES {cells}]->(:Signal)"""

    backend = "neo4j"

    def __init__(self, key: str, driver=None) -> None:
        self.key = key
        self.driver = driver or neo4j_driver()
        self._names: list[str] | None = None

    def _run(self, query: str, **params) -> list:
        with self.driver.session() as session:
            return list(session.run(query, graph=self.key, **params))

    def loaded(self) -> bool:
        """True only for a graph whose build finished (a GraphMeta node is written last)."""
        return bool(self._run("MATCH (g:GraphMeta {graph: $graph}) RETURN g LIMIT 1"))

    def build(self, model: DesignModel) -> None:
        self.top = model.top
        if self.loaded():
            return
        self.drop()                       # remove a half-finished earlier build, if any
        self._run("CREATE INDEX sig_idx IF NOT EXISTS FOR (s:Signal) ON (s.graph, s.name)")
        self._run("CREATE INDEX mod_idx IF NOT EXISTS FOR (m:Module) ON (m.graph, m.path)")
        self._run("UNWIND $rows AS r CREATE (:Module {graph: $graph, path: r.path, type: r.type})",
                  rows=[{"path": p, "type": t} for p, t in model.instances.items()])
        rows = [{**asdict(s), "aliases": list(s.aliases)} for s in model.signals.values()]
        for i in range(0, len(rows), 2000):
            self._run("UNWIND $rows AS r MATCH (m:Module {graph: $graph, path: r.instance}) "
                      "CREATE (m)-[:CONTAINS]->(:Signal {graph: $graph, name: r.name, width: r.width, kind: r.kind, "
                      "module: r.module, instance: r.instance, src: r.src, aliases: r.aliases})", rows=rows[i:i + 2000])
        edges = [{"d": e.driver, "t": e.target, "cells": list(e.cells)} for e in model.edges]
        for i in range(0, len(edges), 2000):
            self._run("UNWIND $rows AS r MATCH (d:Signal {graph: $graph, name: r.d}) "
                      "MATCH (t:Signal {graph: $graph, name: r.t}) CREATE (d)-[:DRIVES {cells: r.cells}]->(t)",
                      rows=edges[i:i + 2000])
        self._run("CREATE (:GraphMeta {graph: $graph, top: $top})", top=model.top)

    def names(self) -> list[str]:
        if self._names is None:
            self._names = [r["n"] for r in self._run("MATCH (s:Signal {graph: $graph}) RETURN s.name AS n")]
        return self._names

    @staticmethod
    def _info(node) -> SignalInfo:
        return SignalInfo(node["name"], node["width"], node["kind"], node["module"], node["instance"],
                          node["src"], tuple(node["aliases"]))

    def info(self, name: str) -> SignalInfo | None:
        rows = self._run("MATCH (s:Signal {graph: $graph, name: $name}) RETURN s", name=name)
        return self._info(rows[0]["s"]) if rows else None

    def in_edges(self, name: str) -> list[Edge]:
        rows = self._run("MATCH (d:Signal {graph: $graph})-[r:DRIVES]->(t:Signal {graph: $graph, name: $name}) "
                         "RETURN d.name AS d, r.cells AS cells ORDER BY d", name=name)
        return [Edge(r["d"], name, tuple(r["cells"])) for r in rows]

    def out_edges(self, name: str) -> list[Edge]:
        rows = self._run("MATCH (d:Signal {graph: $graph, name: $name})-[r:DRIVES]->(t:Signal {graph: $graph}) "
                         "RETURN t.name AS t, r.cells AS cells ORDER BY t", name=name)
        return [Edge(name, r["t"], tuple(r["cells"])) for r in rows]

    def modules_of(self, names: list[str]) -> list[tuple[str, str]]:
        rows = self._run("MATCH (m:Module {graph: $graph})-[:CONTAINS]->(s:Signal {graph: $graph}) "
                         "WHERE s.name IN $names RETURN DISTINCT m.path AS p, m.type AS t", names=names)
        return sorted((r["p"], r["t"]) for r in rows)

    def drop(self) -> None:
        self._run("MATCH (n {graph: $graph}) DETACH DELETE n")


# ---------------------------------------------------------------- backend selection

def neo4j_settings() -> tuple[str, str, str]:
    return (os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
            os.environ.get("NEO4J_USER", "neo4j"),
            os.environ.get("NEO4J_PASSWORD", "flowmedic-graph"))


def neo4j_driver():
    from neo4j import GraphDatabase
    uri, user, password = neo4j_settings()
    driver = GraphDatabase.driver(uri, auth=(user, password), connection_timeout=3,
                                  notifications_min_severity="OFF")
    driver.verify_connectivity()
    return driver


def neo4j_available() -> bool:
    try:
        neo4j_driver().close()
        return True
    except Exception:  # noqa: BLE001 - any failure means "use NetworkX"
        return False


_GRAPHS: dict[tuple[str, str], DesignGraph] = {}
_BACKEND: str | None = None


def backend_name() -> str:
    """FLOWMEDIC_GRAPH_BACKEND: auto (default: Neo4j when reachable, else NetworkX), neo4j, or networkx.
    Decided once per process; falling back is logged to stderr."""
    global _BACKEND
    if _BACKEND is None:
        want = os.environ.get("FLOWMEDIC_GRAPH_BACKEND", "auto").lower()
        _BACKEND = "networkx"
        if want in ("neo4j", "auto"):
            if neo4j_available():
                _BACKEND = "neo4j"
            else:
                print("design graph: Neo4j is not reachable (make neo4j-up), using NetworkX", file=sys.stderr)
    return _BACKEND


def load_graph(workdir: str | Path, backend: str | None = None) -> DesignGraph:
    """The design graph of the RTL in workdir as it is now (rebuilt when the RTL changes)."""
    workdir = Path(workdir).resolve()
    backend = backend or backend_name()
    key = design_key(workdir)
    if (key, backend) in _GRAPHS:
        return _GRAPHS[(key, backend)]
    model = extract(workdir)
    graph: DesignGraph = Neo4jGraph(key) if backend == "neo4j" else NetworkXGraph()
    graph.build(model)
    _GRAPHS[(key, backend)] = graph
    return graph


# ---------------------------------------------------------------- text for the agent

MAX_LINES = 40


def _short(name: str, top: str) -> str:
    return name[len(top) + 1:] if name.startswith(top + ".") else name


def _fmt_edge(level: int, e: Edge, other: str, top: str) -> str:
    where = ", ".join(dict.fromkeys(c.split("@")[1] for c in e.cells if c.split("@")[1])) or "direct"
    types = sorted({c.split("@")[0] for c in e.cells})
    if not types:
        return f"  [{level}] {_short(other, top)}  (same wire: port connection or plain assign)"
    return f"  [{level}] {_short(other, top)}  via {'/'.join(types)} at {where}"


def query_text(graph: DesignGraph, kind: str, signal: str, depth: int = 2) -> str:
    top = graph.top
    if kind == "describe":
        s = graph.describe(signal)
        lines = [f"{_short(s.name, top)}: {s.width}-bit {s.kind} in module {s.module} "
                 f"(instance {_short(s.instance, top) or top}), declared at {s.src or 'unknown'}"]
        if s.aliases:
            lines.append("same wires as (port connections): " + ", ".join(_short(a, top) for a in s.aliases))
        return "\n".join(lines)
    if kind == "users":
        mods = graph.modules_using(signal)
        return "\n".join([f"modules that use {signal}:"] +
                         [f"  {_short(p, top) or top} ({t})" for p, t in mods])
    if kind not in ("drivers", "fanout"):
        raise ValueError("kind must be drivers, fanout, users, or describe")
    rows = graph.drivers_of(signal, depth) if kind == "drivers" else graph.fanout_of(signal, depth)
    name = graph.resolve(signal)
    head = f"{kind} of {_short(name, top)} (depth {depth}; [n] = hops, 'via' = logic and its source line):"
    if not rows:
        return head + ("\n  none: it is a primary input (driven by the testbench) or a constant"
                       if kind == "drivers" else "\n  none: nothing reads it")
    lines = [_fmt_edge(level, e, e.driver if kind == "drivers" else e.target, top) for level, e in rows]
    more = len(lines) - MAX_LINES
    return "\n".join([head, *lines[:MAX_LINES]] + ([f"  ... and {more} more"] if more > 0 else []))
