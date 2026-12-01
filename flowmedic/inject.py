"""Bug injector: builds the benchmark of broken designs with hidden ground truth.

    python -m flowmedic.inject          # same as `make bench`

Steps (all deterministic for a fixed seed):
1. Collect every candidate mutation for each design (see `mutations.py`).
2. For each (design, category) bucket, order candidates round-robin over operators,
   then validate them with `run_all_checks` until the bucket has enough cases. A case is
   kept only if it fails the check that defines its category:
   lint -> lint fails; logic -> sim fails (and lint passes, except blocking `=`);
   synth -> synthesis fails.
3. Balance categories, number the cases, split ~40% dev / 60% test per bucket.
4. Add the hand-written hard tier (`hard_cases.py`), validated per kind, numbered from
   <design>_bug_101, split ~40% dev / 60% test per kind.
5. Write bench/{dev,test}/<case_id>/ (rtl, tb, design.yaml, BUG_REPORT.md),
   bench/_answers/<case_id>.json, bench/manifest.csv (with a tier column), and
   bench/answers.sha256.

Only this module writes `bench/_answers/`; only the scoring code reads it.
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from flowmedic import escalation, noise
from flowmedic.docker import run_in_container
from flowmedic.checks import ChecksResult, load_design, run_all_checks
from flowmedic.config import BENCH_DIR, DESIGNS_DIR, RESULTS_DIR, RUNS_DIR
from flowmedic.hard_cases import E2E_BUGS, FLOW_BUGS, HARD_BUGS, HARD_BUGS_EXT, KINDS, SCALE_BUGS, HardBug, apply_edits, edit_line, kind_problem
from flowmedic.mutations import Mutation, candidates

SEED = 2026
HARD_SEED = 2027
# The normal (mutation-operator) tier is built from these designs only, so adding a design
# (e.g. stopwatch for the hard tier) never changes the normal cases.
TIER1_DESIGNS = ("alu", "counter", "fifo", "pwm", "traffic_fsm", "uart_tx")
HARD_ID_START = 101     # hard cases are numbered <design>_bug_101, 102, ...
# Scale tier (phase 11.2): bugs in the ~3.2k-line rv32_soc (PicoRV32 + SoC glue).
SCALE_DESIGN = "rv32_soc"
SCALE_SEED = 2028
SCALE_PER_CATEGORY = {"lint": 5, "logic": 7, "synth": 4}
SCALE_MAX_VALIDATIONS = 64   # per category; each validation takes ~16 s on this design


@dataclass(frozen=True)
class ExtraTier:
    """A tier built on one design from mutation operators (optionally limited to some files)
    plus hand-written bugs, numbered <design>_bug_001.. and split 40/60 per category."""
    name: str
    design: str
    seed: int
    per_category: dict
    bugs: tuple
    files: tuple = ()          # only mutate these RTL files (empty = all)
    max_validations: int = 64
    id_start: int = 1          # case numbers start here (per design)


EXTRA_TIERS = (
    ExtraTier("scale", SCALE_DESIGN, SCALE_SEED, SCALE_PER_CATEGORY, SCALE_BUGS),
    ExtraTier("e2e", "stream_pipe", 2029, {"logic": 10}, E2E_BUGS,
              files=("rtl/fifo.v", "rtl/counter.v", "rtl/alu.v"), max_validations=96),
    ExtraTier("flow", "", 2030, {}, FLOW_BUGS, id_start=201),   # hand-written only, two designs
)
CATEGORIES_ALL = ("lint", "logic", "synth", "flow")
CATEGORIES = ("lint", "logic", "synth")
PER_BUCKET = 5          # target cases per (design, category)
MAX_PER_BUCKET = 7      # a bucket may give extra cases when another bucket falls short
DEV_FRACTION = 0.4
VALIDATION_SIM_TIMEOUT = 30
WORKERS = 8
SCRATCH = RUNS_DIR / "_inject"

BUG_REPORT = """# Bug report

`make check` failed on design `{design}`.

Please find the root cause and propose a fix.
"""


@dataclass(frozen=True)
class Case:
    design: str
    mutation: Mutation
    mutated_text: str
    failing_checks: tuple[str, ...]


# ---------------------------------------------------------------- candidates

def design_names() -> list[str]:
    """Designs used by the normal tier."""
    return [d for d in TIER1_DESIGNS if (DESIGNS_DIR / d / "design.yaml").exists()]


def ordered_candidates(design: str, category: str, rng: random.Random) -> list[Mutation]:
    """Candidates of one category for one design, round-robin over operators (shuffled)."""
    spec = load_design(DESIGNS_DIR / design)
    by_op: dict[str, list[Mutation]] = {}
    for rtl in spec.rtl:
        text = (DESIGNS_DIR / design / rtl).read_text()
        for op, muts in candidates(text, rtl).items():
            by_op.setdefault(op, []).extend(m for m in muts if m.category == category)
    queues = []
    for op in sorted(by_op):
        muts = list(by_op[op])
        rng.shuffle(muts)
        if muts:
            queues.append(muts)
    rng.shuffle(queues)
    ordered = []
    while any(queues):
        for q in queues:
            if q:
                ordered.append(q.pop(0))
    return ordered


def mutated_text(design: str, mut: Mutation) -> str:
    lines = (DESIGNS_DIR / design / mut.file).read_text().splitlines()
    return "\n".join(mut.apply(lines)) + "\n"


# ---------------------------------------------------------------- validation

VALIDATION_CACHE = RESULTS_DIR / "cache" / "validation"


@dataclass(frozen=True)
class _Check:
    ok: bool


@dataclass(frozen=True)
class Validation:
    """What selection needs from a ChecksResult (also what the disk cache stores)."""
    lint: _Check
    sim: _Check
    synth: _Check

    @property
    def ok(self) -> bool:
        return self.lint.ok and self.sim.ok and self.synth.ok


def _cache_key(design: str, texts: dict[str, str]) -> str:
    """Design sources + the changed files + the checker's own code (a checker change invalidates)."""
    h = hashlib.sha256()
    spec = load_design(DESIGNS_DIR / design)
    flow_files = [p.relative_to(DESIGNS_DIR / design).as_posix() for p in sorted((DESIGNS_DIR / design / "flow").glob("*"))]
    for rel in [*spec.rtl, *spec.tb, "design.yaml", *flow_files]:
        h.update(rel.encode())
        h.update(texts.get(rel, (DESIGNS_DIR / design / rel).read_text()).encode())
    h.update(Path(__file__).with_name("checks.py").read_bytes())
    h.update(str(VALIDATION_SIM_TIMEOUT).encode())
    return h.hexdigest()


def _validate_texts_cached(design: str, texts: dict[str, str]) -> Validation:
    """Run all checks on a mutated copy, reusing a cached outcome for identical inputs.
    Validation is deterministic, so the cache only saves time (make bench, regeneration test)."""
    path = VALIDATION_CACHE / f"{_cache_key(design, texts)}.json"
    if path.exists():
        d = json.loads(path.read_text())
        return Validation(_Check(d["lint"]), _Check(d["sim"]), _Check(d["synth"]))
    r = _run_checks_on_copy(design, texts)
    v = Validation(_Check(r.lint.ok), _Check(r.sim.ok), _Check(r.synth.ok))
    VALIDATION_CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"lint": v.lint.ok, "sim": v.sim.ok, "synth": v.synth.ok}))
    return v


def _run_checks_on_copy(design: str, texts: dict[str, str]) -> ChecksResult:
    digest = hashlib.sha256(json.dumps(texts, sort_keys=True).encode()).hexdigest()[:12]
    work = SCRATCH / f"{design}_{digest}"
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(DESIGNS_DIR / design, work)
    for rel, text in texts.items():
        (work / rel).write_text(text)
    try:
        return run_all_checks(work, log_dir=work / "_logs", sim_timeout=VALIDATION_SIM_TIMEOUT)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def validate(design: str, mut: Mutation, text: str) -> Validation:
    return _validate_texts_cached(design, {mut.file: text})


def failing(result: ChecksResult | Validation) -> tuple[str, ...]:
    return tuple(name for name, r in (("lint", result.lint), ("sim", result.sim), ("synth", result.synth))
                 if not r.ok)


def accepts(category: str, mut: Mutation, result: ChecksResult | Validation) -> bool:
    if category == "lint":
        return not result.lint.ok
    if category == "logic":
        return not result.sim.ok and (result.lint.ok or mut.operator == "blocking_assign")
    return not result.synth.ok


def collect_bucket(design: str, category: str, rng: random.Random, seen: set[str],
                   pool: ThreadPoolExecutor) -> list[Case]:
    """Validate candidates in order (parallel batches). Keep going until the bucket has
    MAX_PER_BUCKET cases and every operator has a case or has run out of candidates.
    Returns cases with one per operator first, so the first PER_BUCKET are diverse."""
    todo = ordered_candidates(design, category, rng)
    remaining = {m.operator for m in todo}
    accepted: list[Case] = []
    covered: set[str] = set()
    pos = 0

    def done() -> bool:
        return len(accepted) >= MAX_PER_BUCKET and not (remaining - covered)

    while pos < len(todo) and not done():
        batch = []
        while pos < len(todo) and len(batch) < 2 * WORKERS:
            mut = todo[pos]
            pos += 1
            if len(accepted) >= MAX_PER_BUCKET and mut.operator in covered:
                continue  # only looking for operators we have no case for yet
            text = mutated_text(design, mut)
            key = hashlib.sha256(f"{design}:{mut.file}:{text}".encode()).hexdigest()
            if key not in seen:
                seen.add(key)
                batch.append((mut, text))
        results = list(pool.map(lambda mt: validate(design, mt[0], mt[1]), batch))
        for (mut, text), result in zip(batch, results):  # keep candidate order: deterministic
            if accepts(category, mut, result):
                accepted.append(Case(design, mut, text, failing(result)))
                covered.add(mut.operator)
        remaining = {m.operator for m in todo[pos:]} | covered
    first, rest, used = [], [], set()
    for c in accepted:
        (rest if c.mutation.operator in used else first).append(c)
        used.add(c.mutation.operator)
    rng.shuffle(first)  # so each design drops a different operator when it has more than PER_BUCKET
    return first + rest


def balance(buckets: dict[tuple[str, str], list[Case]], designs: list[str]) -> list[Case]:
    """Take PER_BUCKET from each bucket, then fill each category's shortfall from bigger buckets."""
    chosen: list[Case] = []
    for category in CATEGORIES:
        target = PER_BUCKET * len(designs)
        picked = {d: buckets[(d, category)][:PER_BUCKET] for d in designs}
        total = sum(len(v) for v in picked.values())
        extra = True
        while total < target and extra:
            extra = False
            for d in designs:
                pool_ = buckets[(d, category)]
                if total < target and len(picked[d]) < len(pool_):
                    picked[d].append(pool_[len(picked[d])])
                    total += 1
                    extra = True
        for d in designs:
            chosen.extend(picked[d])
    return chosen


# ---------------------------------------------------------------- hard tier

@dataclass(frozen=True)
class Entry:
    """One case ready to write: the changed RTL texts plus its hidden answer."""
    case_id: str
    split: str
    design: str
    category: str
    tier: str
    files: dict[str, str]
    answer: dict
    noise_seed: int | None = None   # noisy-log variant (phase 11.5)


NOISY_SEED = 2031
NOISY_PER_TIER = 4          # noisy copies per tier (about 40% dev / 60% test)
NOISY_ID_START = 301


def noisy_entries(entries: list["Entry"]) -> list["Entry"]:
    """Copies of a deterministic subset of each tier whose tool logs get benign noise."""
    rng = random.Random(NOISY_SEED)
    out, numbers = [], {}
    for tier in ("normal", "hard", "scale", "e2e", "flow"):
        pool = sorted((e for e in entries if e.tier == tier), key=lambda e: e.case_id)
        dev = [e for e in pool if e.split == "dev"]
        test = [e for e in pool if e.split == "test"]
        n_dev = round(NOISY_PER_TIER * DEV_FRACTION)
        picks = rng.sample(dev, min(n_dev, len(dev))) + rng.sample(test, min(NOISY_PER_TIER - n_dev, len(test)))
        for e in picks:
            numbers[e.design] = numbers.get(e.design, NOISY_ID_START - 1) + 1
            case_id = f"{e.design}_bug_{numbers[e.design]:03d}"
            answer = {**e.answer, "case_id": case_id, "tier": "noisy", "kind": e.tier, "noisy_of": e.case_id}
            out.append(Entry(case_id, e.split, e.design, e.category, "noisy", e.files, answer,
                             noise_seed=rng.randrange(1, 10**6)))
    return out


def _rtl_texts(design: str) -> dict[str, str]:
    """RTL and flow/ files of a design (the files hand-written bugs may edit)."""
    d = DESIGNS_DIR / design
    texts = {rel: (d / rel).read_text() for rel in load_design(d).rtl}
    if (d / "flow").is_dir():
        texts.update({p.relative_to(d).as_posix(): p.read_text() for p in sorted((d / "flow").iterdir()) if p.is_file()})
    return texts


def validate_texts(design: str, texts: dict[str, str]) -> Validation:
    return _validate_texts_cached(design, texts)


def _top_file(design: str) -> str:
    spec = load_design(DESIGNS_DIR / design)
    return next(rel for rel in spec.rtl if f"module {spec.top}" in (DESIGNS_DIR / design / rel).read_text())


def validate_hard(bug: HardBug, pool: ThreadPoolExecutor) -> tuple[dict[str, str], ChecksResult]:
    """Apply a hard bug and check it behaves as its kind promises. Raises if not."""
    original = _rtl_texts(bug.design)
    mutated = apply_edits(original, bug.edits)
    jobs = [mutated]
    if bug.kind == "two_site":  # each edit alone reverted must still fail
        for k in range(len(bug.edits)):
            jobs.append(apply_edits(original, bug.edits[:k] + bug.edits[k + 1:]))
    results = list(pool.map(lambda t: validate_texts(bug.design, t), jobs))
    problem = kind_problem(bug, results[0])
    if bug.kind == "two_site" and any(r.ok for r in results[1:]):
        problem = "fixing only one of the two edits already passes"
    if bug.kind == "cross_module" and any(e.file == _top_file(bug.design) for e in bug.edits):
        problem = "cross_module bug must not be in the top module's file"
    if problem:
        raise ValueError(f"hard bug invalid ({bug.design}, {bug.kind}: {bug.description}): {problem}")
    return {rel: t for rel, t in mutated.items() if t != original[rel]}, results[0]


def hard_entries(pool: ThreadPoolExecutor, verbose: bool = True) -> list[Entry]:
    rng = random.Random(HARD_SEED)
    validated = []
    for bug in HARD_BUGS:
        changed, result = validate_hard(bug, pool)
        validated.append((bug, changed, failing(result)))
    if verbose:
        print(f"hard tier: {len(validated)} bugs validated", file=sys.stderr)
    order = list(validated)
    rng.shuffle(order)
    numbers: dict[str, int] = {}
    named = []
    for bug, changed, fails in order:
        numbers[bug.design] = numbers.get(bug.design, HARD_ID_START - 1) + 1
        named.append((f"{bug.design}_bug_{numbers[bug.design]}", bug, changed, fails))
    entries = []
    for kind in KINDS:
        group = [n for n in named if n[1].kind == kind]
        rng.shuffle(group)
        n_dev = max(1, round(len(group) * DEV_FRACTION))
        for k, (case_id, bug, changed, fails) in enumerate(group):
            split = "dev" if k < n_dev else "test"
            entries.append(Entry(case_id, split, bug.design, bug.category, "hard", changed,
                                 hard_answer(case_id, bug, changed, fails)))
    return entries


def hard_answer(case_id: str, bug: HardBug, changed: dict[str, str], fails: tuple[str, ...]) -> dict:
    locations = [{"file": e.file, "line": edit_line(changed[e.file], e.new)} for e in bug.edits]
    return {
        "case_id": case_id, "design": bug.design, "category": bug.category, "tier": "hard", "kind": bug.kind,
        "operator": f"hard_{bug.kind}", "file": locations[0]["file"], "line": locations[0]["line"],
        "locations": locations, "description": bug.description,
        "original_snippet": "\n...\n".join(e.old for e in bug.edits),
        "mutated_snippet": "\n...\n".join(e.new for e in bug.edits),
        "failing_checks": list(fails),
    }


def tier_mutation_cases(tier: ExtraTier, pool: ThreadPoolExecutor, rng: random.Random,
                        verbose: bool, seen: set[str] | None = None) -> list[Case]:
    """Validated mutation-operator cases for an extra tier, per category (bounded scan).
    `seen` holds sha256("file:text") of cases that already exist, so they are not picked again."""
    cases: list[Case] = []
    if not tier.per_category:
        return cases
    seen = set() if seen is None else seen
    for category, target in tier.per_category.items():
        todo = [m for m in ordered_candidates(tier.design, category, rng) if not tier.files or m.file in tier.files]
        todo = todo[: tier.max_validations]
        accepted: list[Case] = []
        for start in range(0, len(todo), 2 * WORKERS):
            if len(accepted) >= target:
                break
            batch = []
            for mut in todo[start: start + 2 * WORKERS]:
                text = mutated_text(tier.design, mut)
                key = hashlib.sha256(f"{mut.file}:{text}".encode()).hexdigest()
                if key not in seen:
                    seen.add(key)
                    batch.append((mut, text))
            results = list(pool.map(lambda mt: validate(tier.design, mt[0], mt[1]), batch))
            for (mut, text), result in zip(batch, results):
                if len(accepted) < target and accepts(category, mut, result):
                    accepted.append(Case(tier.design, mut, text, failing(result)))
        if verbose:
            print(f"{tier.name} {category:6} {len(accepted)} valid", file=sys.stderr)
        cases += accepted
    return cases


def tier_entries(tier: ExtraTier, pool: ThreadPoolExecutor, verbose: bool = True) -> list[Entry]:
    """Mutation cases plus the tier's hand-written bugs, numbered and split together."""
    rng = random.Random(tier.seed)
    items: list[tuple[str, dict, str, dict]] = []   # (category, files, kind, answer-without-id)
    for case in tier_mutation_cases(tier, pool, rng, verbose):
        items.append((case.mutation.category, {case.mutation.file: case.mutated_text}, f"{tier.name}_mutation",
                      answer_record("PLACEHOLDER", case)))
    for bug in tier.bugs:
        changed, result = validate_hard(bug, pool)
        items.append((bug.category, changed, bug.kind, hard_answer("PLACEHOLDER", bug, changed, failing(result))))
    rng.shuffle(items)
    entries = []
    for category in CATEGORIES_ALL:
        group = [it for it in items if it[0] == category]
        n_dev = max(1, round(len(group) * DEV_FRACTION)) if len(group) >= 2 else 0
        entries += [(it, "dev" if k < n_dev else "test") for k, it in enumerate(group)]
    out, numbers = [], {}
    for (category, files, kind, base), split in entries:
        design = base["design"]
        numbers[design] = numbers.get(design, tier.id_start - 1) + 1
        case_id = f"{design}_bug_{numbers[design]:03d}"
        answer = {**base, "case_id": case_id, "tier": tier.name, "kind": kind}
        out.append(Entry(case_id, split, design, category, tier.name, files, answer))
    return out


ESCALATION_SEED = 2032
ESCALATION_ID_START = 401
ESCALATION_CONTROLS = 9


def _clean_runtime_ns(design: str) -> int:
    """Simulated time (ns) at which the design's clean visible testbench finishes."""
    spec = load_design(DESIGNS_DIR / design)
    vvp = f"/tmp/flowmedic_rt_{design}.vvp"
    cwd = f"designs/{design}"
    run_in_container(["iverilog", "-g2012", "-s", spec.tb_top, "-o", vvp, *spec.rtl, *spec.tb], cwd=cwd)
    out = run_in_container(["vvp", "-n", vvp], cwd=cwd).stdout
    m = re.search(r"\$finish called at (\d+) \(1ps\)", out)
    if not m:
        raise RuntimeError(f"could not measure the runtime of {design}'s testbench")
    return int(m.group(1)) // 1000


def _flaky_ok(design: str, files: dict[str, str]) -> bool:
    """A flaky case must pass with a pinned seed of 0 and fail with a pinned seed of 999."""
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:12]
    work = SCRATCH / f"{design}_flaky_{digest}"
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(DESIGNS_DIR / design, work)
    for rel, text in files.items():
        (work / rel).write_text(text)
    spec = load_design(work)
    cwd = work.relative_to(DESIGNS_DIR.parent).as_posix()
    vvp = f"/tmp/flowmedic_flaky_{digest}.vvp"
    try:
        run_in_container(["iverilog", "-g2012", "-s", spec.tb_top, "-o", vvp, *spec.rtl, *spec.tb], cwd=cwd)
        calm = run_in_container(["vvp", "-n", vvp, "+FLAKY_SEED=0"], cwd=cwd)
        stormy = run_in_container(["vvp", "-n", vvp, "+FLAKY_SEED=999"], cwd=cwd)
        return calm.ok and "ALL TESTS PASSED" in calm.stdout and not stormy.ok
    finally:
        shutil.rmtree(work, ignore_errors=True)


def escalation_entries(entries: list[Entry], pool: ThreadPoolExecutor, verbose: bool = True) -> list[Entry]:
    """Cases whose right answer is to escalate, plus real-bug controls on the same designs."""
    rng = random.Random(ESCALATION_SEED)
    items: list[tuple[str, Entry | None, escalation.EscalationCase | None]] = []
    for ec in escalation.CASES:
        spec = load_design(DESIGNS_DIR / ec.design)
        tb_rel = spec.tb[0]
        tb_text = (DESIGNS_DIR / ec.design / tb_rel).read_text()
        if ec.flaky:
            new_tb = escalation.make_flaky(tb_text, _clean_runtime_ns(ec.design))
            files = {tb_rel: new_tb, "SPEC.md": escalation.SPECS[ec.design]}
            if not _flaky_ok(ec.design, files):
                raise ValueError(f"flaky case on {ec.design} is not flaky as promised")
            line = new_tb[: new_tb.index("idle_cycles = rand_seed % 1000")].count("\n") + 1
        else:
            new_tb = tb_text
            for rel, old, new in ec.edits:
                if new_tb.count(old) != 1:
                    raise ValueError(f"escalation edit anchor not unique in {ec.design}: {old[:60]!r}")
                new_tb = new_tb.replace(old, new)
            files = {tb_rel: new_tb, "SPEC.md": escalation.SPECS[ec.design]}
            if validate_texts(ec.design, {tb_rel: new_tb}).ok:
                raise ValueError(f"escalation case on {ec.design} ({ec.escalation}) does not fail")
            new_first = ec.edits[0][2].split("\n")
            line = new_tb[: new_tb.index(ec.edits[0][2])].count("\n") + 1 + \
                next((i for i, l in enumerate(new_first) if l not in ec.edits[0][1]), 0)
        answer = {"case_id": "PLACEHOLDER", "design": ec.design, "category": "escalate", "action": "escalate",
                  "escalation": ec.escalation, "operator": f"escalate_{ec.escalation}", "file": tb_rel, "line": line,
                  "description": ec.description, "original_snippet": "", "mutated_snippet": "",
                  "failing_checks": ["sim"]}
        items.append((ec.escalation, Entry("", "", ec.design, "escalate", "escalation", files, answer), ec))
    designs = sorted({ec.design for ec in escalation.CASES})
    controls = sorted((e for e in entries if e.tier == "normal" and e.design in designs), key=lambda e: e.case_id)
    for e in rng.sample(controls, ESCALATION_CONTROLS):
        files = {**e.files, "SPEC.md": escalation.SPECS[e.design]}
        answer = {**e.answer, "action": "fix", "escalation": None, "control_of": e.case_id}
        # a control keeps its source case's split, so the same bug never sits in both dev and test
        items.append(("real_bug", Entry("", e.split, e.design, e.category, "escalation", files, answer), None))
    rng.shuffle(items)
    out, numbers = [], {}
    for kind in ("testbench_bug", "flaky_test", "ambiguous_spec", "real_bug"):
        group = [it for it in items if it[0] == kind]
        n_dev = max(1, round(len(group) * DEV_FRACTION))
        for k, (_, e, _) in enumerate(group):
            numbers[e.design] = numbers.get(e.design, ESCALATION_ID_START - 1) + 1
            case_id = f"{e.design}_bug_{numbers[e.design]:03d}"
            answer = {**e.answer, "case_id": case_id, "tier": "escalation", "kind": kind}
            split = e.split or ("dev" if k < n_dev else "test")   # controls inherit their source's split
            out.append(Entry(case_id, split, e.design, e.category, "escalation", e.files, answer))
    if verbose:
        print(f"escalation: {len(out)} cases ({ESCALATION_CONTROLS} real-bug controls)", file=sys.stderr)
    return out


# Phase 10: more scale, e2e and hard *test* cases (owner: at least 30 test cases per tier). They are
# generated after every other tier, with their own seeds and ID ranges, so every earlier case (and
# the noisy/escalation copies chosen from them) stays byte-identical.
EXTENSIONS = (
    ExtraTier("scale", SCALE_DESIGN, 2033, {"lint": 6, "logic": 8, "synth": 5}, (), max_validations=128,
              id_start=501),
    ExtraTier("e2e", "stream_pipe", 2034, {"logic": 23}, (), max_validations=192, id_start=501),  # any RTL file
)
HARD_EXT_ID_START = 121


def extension_entries(entries: list[Entry], pool: ThreadPoolExecutor, verbose: bool = True) -> list[Entry]:
    seen = {hashlib.sha256(f"{f}:{t}".encode()).hexdigest() for e in entries for f, t in e.files.items()}
    out: list[Entry] = []
    for tier in EXTENSIONS:
        rng = random.Random(tier.seed)
        cases = tier_mutation_cases(tier, pool, rng, verbose, seen=seen)
        rng.shuffle(cases)
        for k, case in enumerate(cases):
            case_id = f"{case.design}_bug_{tier.id_start + k:03d}"
            answer = {**answer_record(case_id, case), "tier": tier.name, "kind": f"{tier.name}_mutation"}
            out.append(Entry(case_id, "test", case.design, case.mutation.category, tier.name,
                             {case.mutation.file: case.mutated_text}, answer))
    numbers: dict[str, int] = {}
    for bug in HARD_BUGS_EXT:
        changed, result = validate_hard(bug, pool)
        numbers[bug.design] = numbers.get(bug.design, HARD_EXT_ID_START - 1) + 1
        case_id = f"{bug.design}_bug_{numbers[bug.design]}"
        out.append(Entry(case_id, "test", bug.design, bug.category, "hard", changed,
                         hard_answer(case_id, bug, changed, failing(result))))
    if verbose:
        print(f"phase 10 extension: {len(out)} test cases", file=sys.stderr)
    return out


def normal_entries(named: list[tuple[str, str, Case]]) -> list[Entry]:
    out = []
    for case_id, split, case in named:
        answer = {**answer_record(case_id, case), "tier": "normal", "kind": "normal"}
        out.append(Entry(case_id, split, case.design, case.mutation.category, "normal",
                         {case.mutation.file: case.mutated_text}, answer))
    return out


# ---------------------------------------------------------------- output

def assign_ids_and_splits(cases: list[Case], rng: random.Random) -> list[tuple[str, str, Case]]:
    """Shuffle (so IDs don't reveal category), number per design, split per bucket."""
    order = list(cases)
    rng.shuffle(order)
    counters: dict[str, int] = {}
    named = []
    for c in order:
        counters[c.design] = counters.get(c.design, 0) + 1
        named.append((f"{c.design}_bug_{counters[c.design]:03d}", c))
    out = []
    for design in sorted({c.design for c in cases}):
        for category in CATEGORIES:
            bucket = [(cid, c) for cid, c in named if c.design == design and c.mutation.category == category]
            rng.shuffle(bucket)  # so dev cases don't always get the lowest IDs
            n_dev = max(1, round(len(bucket) * DEV_FRACTION)) if len(bucket) >= 2 else 0
            for k, (cid, c) in enumerate(bucket):
                out.append((cid, "dev" if k < n_dev else "test", c))
    return sorted(out, key=lambda t: t[0])


def answer_record(case_id: str, case: Case) -> dict:
    m = case.mutation
    original = (DESIGNS_DIR / case.design / m.file).read_text().splitlines()
    return {
        "case_id": case_id,
        "design": case.design,
        "category": m.category,
        "operator": m.operator,
        "file": m.file,
        "line": m.line,
        "description": m.description,
        "original_snippet": m.original_snippet(original),
        "mutated_snippet": m.mutated_snippet(),
        "failing_checks": list(case.failing_checks),
    }


HIDDEN_SRC = Path(__file__).resolve().parent / "hidden_tb"


def answers_digest(answers_dir: Path) -> str:
    """Digest of every file under _answers (answers and hidden tests)."""
    h = hashlib.sha256()
    for f in sorted(p for p in answers_dir.rglob("*") if p.is_file()):
        h.update(f.relative_to(answers_dir).as_posix().encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def write_hidden_tests(answers_dir: Path) -> list[str]:
    """Copy each design's hidden regression testbench (flowmedic/hidden_tb/) into
    _answers/hidden_tests/<design>/ with a hidden.yaml (tb_top, tests)."""
    designs = sorted(p.name for p in DESIGNS_DIR.iterdir() if (p / "design.yaml").exists())
    for design in designs:
        src = HIDDEN_SRC / f"{design}_hidden_tb.v"
        if not src.exists():
            raise FileNotFoundError(f"missing hidden testbench for {design}: {src}")
        dest = answers_dir / "hidden_tests" / design
        dest.mkdir(parents=True, exist_ok=True)
        text = src.read_text()
        shutil.copyfile(src, dest / src.name)
        tests = re.findall(r'should_run\("(\w+)"\)', text)
        (dest / "hidden.yaml").write_text(f"tb_top: {design}_hidden_tb\ntb: [{src.name}]\ntests: [{', '.join(tests)}]\n")
    return designs


def write_bench(out_root: Path, entries: list[Entry]) -> None:
    noise_table: dict[str, int] = {}
    for sub_ in ("dev", "test", "_answers"):
        shutil.rmtree(out_root / sub_, ignore_errors=True)
        (out_root / sub_).mkdir(parents=True)
    rows = []
    for e in sorted(entries, key=lambda x: x.case_id):
        dest = out_root / e.split / e.case_id
        src = DESIGNS_DIR / e.design
        spec = load_design(src)
        flow_files = [p.relative_to(src).as_posix() for p in sorted((src / "flow").iterdir())] \
            if (src / "flow").is_dir() else []
        for rel in [*spec.rtl, *spec.tb, "design.yaml", *flow_files]:
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / rel, dest / rel)
        for rel, text in e.files.items():
            (dest / rel).write_text(text)
        (dest / "BUG_REPORT.md").write_text(BUG_REPORT.format(design=e.design))
        answer = e.answer
        if e.noise_seed is not None:
            noise_table[e.case_id] = e.noise_seed
            answer = {**answer, "noise_locations": noise.noise_locations(e.noise_seed, dest, spec.rtl)}
        (out_root / "_answers" / f"{e.case_id}.json").write_text(json.dumps(answer, indent=2, sort_keys=True) + "\n")
        rows.append({"case_id": e.case_id, "split": e.split, "design": e.design, "category": e.category,
                     "tier": e.tier})
    with open(out_root / "manifest.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["case_id", "split", "design", "category", "tier"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (out_root / "noise.json").write_text(json.dumps(noise_table, indent=2, sort_keys=True) + "\n")
    write_hidden_tests(out_root / "_answers")
    (out_root / "answers.sha256").write_text(answers_digest(out_root / "_answers") + "\n")


def summary_table(entries: list[Entry]) -> str:
    designs = sorted({e.design for e in entries})
    lines = ["| design | lint | logic | synth | hard | scale/e2e | total | dev | test |", "|---|---|---|---|---|---|---|---|---|"]
    for d in designs + ["**total**"]:
        rows = [e for e in entries if d == "**total**" or e.design == d]
        normal = [e for e in rows if e.tier == "normal"]
        counts = [sum(1 for e in normal if e.category == k) for k in CATEGORIES]
        hard = sum(1 for e in rows if e.tier == "hard")
        scale = sum(1 for e in rows if e.tier in ("scale", "e2e"))
        dev = sum(1 for e in rows if e.split == "dev")
        lines.append(f"| {d} | " + " | ".join(map(str, counts)) + f" | {hard} | {scale} | {len(rows)} | {dev} | {len(rows) - dev} |")
    return "\n".join(lines)


def generate(out_root: Path = BENCH_DIR, seed: int = SEED, verbose: bool = True) -> list[Entry]:
    rng = random.Random(seed)
    designs = design_names()
    seen: set[str] = set()
    buckets: dict[tuple[str, str], list[Case]] = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for d in designs:
            for category in CATEGORIES:
                buckets[(d, category)] = collect_bucket(d, category, rng, seen, pool)
                if verbose:
                    print(f"{d:12} {category:6} {len(buckets[(d, category)])} valid", file=sys.stderr)
        named = assign_ids_and_splits(balance(buckets, designs), rng)
        entries = normal_entries(named) + hard_entries(pool, verbose)
        for tier in EXTRA_TIERS:
            entries += tier_entries(tier, pool, verbose)
        entries += noisy_entries(entries)
        entries += escalation_entries(entries, pool, verbose)
        entries += extension_entries(entries, pool, verbose)
    write_bench(out_root, entries)
    shutil.rmtree(SCRATCH, ignore_errors=True)
    return entries


def main() -> None:
    entries = generate()
    print(summary_table(entries))
    ops: dict[str, int] = {}
    for e in entries:
        ops[e.answer["operator"]] = ops.get(e.answer["operator"], 0) + 1
    print("\noperators: " + ", ".join(f"{k}={v}" for k, v in sorted(ops.items())))


if __name__ == "__main__":
    main()
