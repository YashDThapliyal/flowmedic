"""The bug benchmark: every case is really broken, answers stay hidden, and it regenerates identically.

These tests never open bench/_answers/ (only scoring code reads it). Determinism of the
answers is checked through bench/answers.sha256, which the injector writes.
"""
import csv
import filecmp
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from flowmedic import inject
from flowmedic.checks import load_design, run_all_checks
from flowmedic.config import BENCH_DIR, DESIGNS_DIR, RUNS_DIR

pytestmark = pytest.mark.docker

IGNORE = filecmp.DEFAULT_IGNORES + [".DS_Store"]  # Finder litter (gitignored)


def manifest():
    with open(BENCH_DIR / "manifest.csv") as f:
        return list(csv.DictReader(f))


def case_dirs():
    return sorted(p for split in ("dev", "test") for p in (BENCH_DIR / split).iterdir() if p.is_dir())


def test_manifest_matches_folders():
    rows = manifest()
    assert {(r["split"], r["case_id"]) for r in rows} == {(p.parent.name, p.name) for p in case_dirs()}
    assert len({r["case_id"] for r in rows}) == len(rows)
    answer_names = {p.stem for p in (BENCH_DIR / "_answers").glob("*.json")}  # names only, never contents
    assert answer_names == {r["case_id"] for r in rows}
    assert list(rows[0].keys()) == ["case_id", "split", "design", "category", "tier"]
    assert {r["tier"] for r in rows} == {"normal", "hard", "scale", "e2e", "flow", "noisy", "escalation"}


def test_size_balance_and_split():
    rows = [r for r in manifest() if r["tier"] == "normal"]
    assert 60 <= len(rows) <= 100
    designs = {r["design"] for r in rows}
    assert designs == set(inject.design_names())
    for cat in inject.CATEGORIES:
        n = sum(r["category"] == cat for r in rows)
        assert n >= len(rows) // 4, f"category {cat} underrepresented: {n}"
        for split in ("dev", "test"):
            assert any(r["category"] == cat and r["split"] == split for r in rows)
    for d in designs:
        for split in ("dev", "test"):
            assert any(r["design"] == d and r["split"] == split for r in rows)
    dev = sum(r["split"] == "dev" for r in rows) / len(rows)
    assert 0.3 <= dev <= 0.5


def test_no_answers_or_hints_inside_case_folders():
    for case in case_dirs():
        files = {p.relative_to(case).as_posix() for p in case.rglob("*") if p.is_file()}
        spec = load_design(case)
        flow = {f for f in files if f.startswith("flow/")}
        assert flow <= {"flow/filelist.f", "flow/params.yaml", "flow/synth.ys"}, case
        extra = {"SPEC.md"} if TIERS[case.name] == "escalation" else set()   # escalation tier ships a spec
        assert files - flow - extra == {*spec.rtl, *spec.tb, "design.yaml", "BUG_REPORT.md"}, case
        if extra:
            assert (case / "SPEC.md").exists()
        report = (case / "BUG_REPORT.md").read_text()
        for leak in ("lint", "logic", "synth", "line", "operator", "category"):
            assert leak not in report.lower(), f"{case.name} bug report mentions {leak!r}"
        for cat in inject.CATEGORIES:
            assert cat not in case.name


TIERS = {r["case_id"]: r["tier"] for r in manifest()}


def test_each_case_changes_exactly_one_rtl_file_and_never_tb():
    for case in case_dirs():
        design = case.name.rsplit("_bug_", 1)[0]
        hard = TIERS[case.name] in ("hard", "scale", "noisy")   # hand-written bugs may edit two files
        spec = load_design(DESIGNS_DIR / design)
        assert filecmp.cmp(case / "design.yaml", DESIGNS_DIR / design / "design.yaml", shallow=False)
        if TIERS[case.name] == "escalation":   # escalate cases change the testbench (by design); controls the RTL
            changed = [r for r in spec.rtl if not filecmp.cmp(case / r, DESIGNS_DIR / design / r, shallow=False)]
            tb_changed = [t for t in spec.tb if not filecmp.cmp(case / t, DESIGNS_DIR / design / t, shallow=False)]
            assert (len(tb_changed) == 1 and not changed) or (not tb_changed and len(changed) == 1), case.name
            continue
        for tb in spec.tb:
            assert filecmp.cmp(case / tb, DESIGNS_DIR / design / tb, shallow=False), f"{case.name} changed {tb}"
        changed = [r for r in spec.rtl if not filecmp.cmp(case / r, DESIGNS_DIR / design / r, shallow=False)]
        flow_changed = [p.relative_to(case).as_posix() for p in (case / "flow").glob("*")
                        if not filecmp.cmp(p, DESIGNS_DIR / design / "flow" / p.name, shallow=False)] \
            if (case / "flow").is_dir() else []
        if TIERS[case.name] == "flow" or (TIERS[case.name] == "noisy" and flow_changed):
            assert not changed and 1 <= len(flow_changed) <= 2, case.name   # configuration bug
            continue
        assert not flow_changed, case.name
        assert (1 <= len(changed) <= 2) if hard else len(changed) == 1, case.name


def test_every_case_fails_a_check(container):
    # Escalate cases include flaky tests that fail on ~85% of runs by design; the injector
    # validates them with pinned seeds (+FLAKY_SEED=0 passes, 999 fails) instead.
    categories = {r["case_id"]: r["category"] for r in manifest()}
    cases = [c for c in case_dirs() if categories[c.name] != "escalate"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda c: run_all_checks(c, sim_timeout=inject.VALIDATION_SIM_TIMEOUT), cases))
    passing = [c.name for c, r in zip(cases, results) if r.ok]
    assert not passing, f"cases that pass every check: {passing}"
    by_id = {r["case_id"]: r["category"] for r in manifest()}
    for c, r in zip(cases, results):  # the failing check matches the category
        cat = by_id[c.name]
        failed = {"lint": not r.lint.ok, "logic": not r.sim.ok, "synth": not r.synth.ok, "flow": not r.ok}
        assert failed[cat], f"{c.name} ({cat}) does not fail its category's check"


def test_regenerating_gives_identical_output(container):
    out = RUNS_DIR / "_pytest" / "bench_regen"
    shutil.rmtree(out, ignore_errors=True)
    try:
        inject.generate(out_root=out, verbose=False)
        assert (out / "manifest.csv").read_bytes() == (BENCH_DIR / "manifest.csv").read_bytes()
        assert (out / "answers.sha256").read_text() == (BENCH_DIR / "answers.sha256").read_text()
        assert (out / "noise.json").read_text() == (BENCH_DIR / "noise.json").read_text()
        for split in ("dev", "test"):
            cmp = filecmp.dircmp(out / split, BENCH_DIR / split, ignore=IGNORE)
            _assert_same_tree(cmp)
    finally:
        shutil.rmtree(out, ignore_errors=True)


def _assert_same_tree(cmp: filecmp.dircmp) -> None:
    assert not cmp.left_only and not cmp.right_only, (cmp.left, cmp.left_only, cmp.right_only)
    _, mismatch, errors = filecmp.cmpfiles(cmp.left, cmp.right, cmp.common_files, shallow=False)
    assert not mismatch and not errors, (cmp.left, mismatch, errors)
    for sub in cmp.subdirs.values():
        _assert_same_tree(sub)


def test_mutation_operators_find_candidates():
    """Every operator applies somewhere in the six designs (a dead operator is a silent bug)."""
    from flowmedic.mutations import OPERATORS, candidates
    found = set()
    for d in inject.design_names():
        for rtl in load_design(DESIGNS_DIR / d).rtl:
            found |= set(candidates((DESIGNS_DIR / d / rtl).read_text(), rtl))
    names = {op.__name__.removeprefix("op_") for ops in OPERATORS.values() for op in ops}
    expected = {"width_change", "misspell_signal", "remove_end", "compare_op", "equality_op", "inc_dec",
                "off_by_one", "reset_value", "invert_condition", "swap_case_branches", "swap_operands",
                "blocking_assign", "remove_default", "second_driver", "leftover_tieoff", "comb_loop"}
    assert found == expected
    assert len(names) == len(expected)


def test_mutations_skip_comments():
    from flowmedic.mutations import candidates
    text = "module m(input wire a, output wire y);\n    // if (a == 1) y <= a + 1'b1;\n    assign y = a;\nendmodule\n"
    found = candidates(text, "rtl/m.v")
    assert all(m.line != 2 for muts in found.values() for m in muts)


def test_hard_tier_present_in_both_splits_for_every_kind():
    from flowmedic.hard_cases import HARD_BUGS, KINDS
    from flowmedic.hard_cases import HARD_BUGS_EXT
    hard = [r for r in manifest() if r["tier"] == "hard"]
    # the original 24 hand-written bugs plus the phase 10 extension (test split only, numbered from 121)
    assert len(HARD_BUGS) == 24
    assert len(hard) == len(HARD_BUGS) + len(HARD_BUGS_EXT)
    assert all(int(r["case_id"].rsplit("_bug_", 1)[1]) >= inject.HARD_ID_START for r in hard)
    assert {b.kind for b in HARD_BUGS} == set(KINDS)
    for kind in KINDS:
        assert sum(b.kind == kind for b in HARD_BUGS) == 6
    # every kind appears in both splits (same seeded split the injector uses; no tool runs)
    splits_by_kind = {}
    for e in _hard_entries_without_validation():
        splits_by_kind.setdefault(e[1], set()).add(e[0])
    assert all(v == {"dev", "test"} for v in splits_by_kind.values()), splits_by_kind


def _hard_entries_without_validation():
    """(split, kind) for every hard bug, using the injector's deterministic split (no tool runs)."""
    import random
    from flowmedic.hard_cases import HARD_BUGS, KINDS
    rng = random.Random(inject.HARD_SEED)
    order = list(HARD_BUGS)
    rng.shuffle(order)
    out = []
    for kind in KINDS:
        group = [b for b in order if b.kind == kind]
        rng.shuffle(group)
        n_dev = max(1, round(len(group) * inject.DEV_FRACTION))
        out += [("dev" if k < n_dev else "test", kind) for k in range(len(group))]
    return out


def test_hard_answer_lines_point_at_the_edits():
    """edit_line on the mutated text gives the line where each edit's new text starts."""
    from flowmedic.hard_cases import HARD_BUGS, HARD_BUGS_EXT, apply_edits, edit_line
    for bug in HARD_BUGS + HARD_BUGS_EXT:
        texts = inject._rtl_texts(bug.design)
        changed = apply_edits(texts, bug.edits)
        for e in bug.edits:
            line = edit_line(changed[e.file], e.new)
            line_text = changed[e.file].splitlines()[line - 1]
            assert e.new.splitlines()[0] in line_text, (bug.description, line, line_text)


def test_hidden_suites_present_for_every_design():
    """File names only (contents stay unread): one hidden suite per design under _answers."""
    designs = sorted(p.name for p in DESIGNS_DIR.iterdir() if (p / "design.yaml").exists())
    hidden = BENCH_DIR / "_answers" / "hidden_tests"
    for d in designs:
        assert (hidden / d / "hidden.yaml").exists() and (hidden / d / f"{d}_hidden_tb.v").exists()
    for case in case_dirs():   # never inside a case folder
        assert not any("hidden" in p.name for p in case.rglob("*"))


def test_scale_tier_on_the_large_design():
    from flowmedic.hard_cases import SCALE_BUGS
    scale = [r for r in manifest() if r["tier"] == "scale"]
    assert {r["design"] for r in scale} == {inject.SCALE_DESIGN}
    assert len(scale) >= 10 + len(SCALE_BUGS) - 3   # mutation cases + hand-written ones
    assert {r["split"] for r in scale} == {"dev", "test"}
    assert {r["category"] for r in scale} == {"lint", "logic", "synth"}


def test_flow_tier_present():
    from flowmedic.hard_cases import FLOW_BUGS
    flow = [r for r in manifest() if r["tier"] == "flow"]
    assert len(flow) == len(FLOW_BUGS) and {r["category"] for r in flow} == {"flow"}
    assert {r["split"] for r in flow} == {"dev", "test"}
    assert {r["design"] for r in flow} == {"stream_pipe", "rv32_soc"}


def test_noisy_variants_are_hidden_from_case_folders():
    import json
    table = json.loads((BENCH_DIR / "noise.json").read_text())
    noisy = {r["case_id"] for r in manifest() if r["tier"] == "noisy"}
    assert set(table) == noisy and len(noisy) == 20
    for case in case_dirs():
        if case.name in noisy:
            assert not any("noise" in p.name for p in case.rglob("*"))
            assert "noise" not in (case / "design.yaml").read_text()


def test_escalation_tier_shape():
    rows = [r for r in manifest() if r["tier"] == "escalation"]
    esc = [r for r in rows if r["category"] == "escalate"]
    assert len(esc) == 9 and len(rows) == 18          # half real-bug controls
    assert {r["split"] for r in esc} == {"dev", "test"}


def test_phase10_extension_reaches_30_test_cases_per_tier():
    """Phase 10: scale, e2e and hard each have at least 30 test cases; the added cases are test-only,
    numbered in their own ranges, and every extension bug kind is represented."""
    from flowmedic.hard_cases import HARD_BUGS_EXT, KINDS
    rows = manifest()
    for tier in ("scale", "e2e", "hard"):
        assert sum(r["tier"] == tier and r["split"] == "test" for r in rows) >= 30, tier
    num = lambda r: int(r["case_id"].rsplit("_bug_", 1)[1])          # noqa: E731
    ext = [r for r in rows if (r["tier"] in ("scale", "e2e") and num(r) >= 501)
           or (r["tier"] == "hard" and num(r) >= inject.HARD_EXT_ID_START)]
    assert ext and all(r["split"] == "test" for r in ext)
    assert sum(r["tier"] == "hard" for r in ext) == len(HARD_BUGS_EXT)
    assert {b.kind for b in HARD_BUGS_EXT} == set(KINDS)
    # e2e extension cases may mutate any stream_pipe file; scale ones span lint, logic and synth
    assert {r["category"] for r in ext if r["tier"] == "scale"} == {"lint", "logic", "synth"}


def _pre_phase10_digest() -> tuple[int, str]:
    """sha256 over every file of the cases that existed before phase 10 (not the _answers folder)."""
    import hashlib
    h, n = hashlib.sha256(), 0
    for case in case_dirs():
        num = int(case.name.rsplit("_bug_", 1)[1])
        tier = TIERS[case.name]
        if (tier in ("scale", "e2e") and num >= 501) or (tier == "hard" and num >= inject.HARD_EXT_ID_START):
            continue
        n += 1
        for f in sorted(p for p in case.rglob("*") if p.is_file() and p.name != ".DS_Store"):
            h.update(f.relative_to(BENCH_DIR).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return n, h.hexdigest()


def test_pre_phase10_cases_unchanged():
    """Phase 10 added cases after every other tier; the 193 earlier case folders must stay byte-identical."""
    n, digest = _pre_phase10_digest()
    stored = (Path(__file__).parent / "data" / "pre_phase10_cases.sha256").read_text().split()
    assert n == 193 and [str(n), digest] == stored
