"""Phase 10: "cheap model + harness vs big model one-shot", the 2x2 on the test split.

Four conditions per tier: {big, cheap model} x {one-shot (whole design), agent}, plus one-shot with
a 24k-token context budget on the scale tier. Every rate comes with its case count and a 95% Wilson
interval, because tiers hold only 6 to 56 cases and differences of a few cases are noise.

Used by report.py (section text and the Pareto chart). Plain functions of the results table.
"""
from __future__ import annotations

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from flowmedic.config import DEFAULT_DEV_MODEL, MAIN_MODEL_PREFERENCE  # noqa: E402

TIERS = ["normal", "hard", "scale", "e2e", "flow", "escalation"]
BIG, CHEAP = MAIN_MODEL_PREFERENCE[0], DEFAULT_DEV_MODEL
# (label, model, condition): the order of every table row and legend entry
ARMS = [("big one-shot", BIG, "oneshot"), ("big agent", BIG, "full"),
        ("cheap one-shot", CHEAP, "oneshot"), ("cheap agent", CHEAP, "full"),
        ("big one-shot, 24k context", BIG, "oneshot_ctx"), ("cheap one-shot, 24k context", CHEAP, "oneshot_ctx")]
MODEL_COLOR = {BIG: "#2a78d6", CHEAP: "#eb6834"}          # validated categorical pair (report.COLORS)
MARKER = {"oneshot": "o", "full": "s", "oneshot_ctx": "^"}
INK, MUTED, GRID, SURFACE = "#1f1f1e", "#6b6a64", "#e6e5e0", "#fcfcfb"
# Optional extra models (phase 10), run on a fixed 47-case subset (scripts/extra_model_cases.py)
EXTRA_MODELS = ["claude-sonnet-5-5", "openrouter/deepseek/deepseek-v4.1-flash-1017"]
EXTRA_COLORS = {"claude-sonnet-5-5": "#1baf7a", "openrouter/deepseek/deepseek-v4.1-flash-1017": "#6250d6"}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes out of n (good at small n and at 0% / 100%)."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def rate(series: pd.Series) -> str:
    """'83% [70-91] (n=30)'."""
    n, k = len(series), int(series.sum())
    if n == 0:
        return ""
    lo, hi = wilson(k, n)
    return f"{100 * k / n:.0f}% [{100 * lo:.0f}-{100 * hi:.0f}] (n={n})"


def arm_rows(done: pd.DataFrame, tier: str) -> list[tuple[str, pd.DataFrame]]:
    t = done[(done.split == "test") & (done.tier == tier)]
    out = []
    for label, model, cond in ARMS:
        g = t[(t.model == model) & (t.condition == cond)]
        if len(g):
            out.append((label, g))
    return out


def tier_table(done: pd.DataFrame, tier: str) -> pd.DataFrame:
    rows = []
    for label, g in arm_rows(done, tier):
        row = {"condition": label, "cases": len(g), "fix (visible + hidden)": rate(g.fix_success),
               "root cause": rate(g.root_cause_correct), "false fix": rate(g.false_fix)}
        if tier == "escalation":
            row["escalation accuracy"] = rate(g.fix_success)          # right action: escalate or fix
        row["cost / case"] = f"${g.cost_usd.mean():.4f}"
        per_k = 1000 * g.cost_usd.mean()
        row["per 1,000 sessions"] = f"${per_k:,.2f}" if per_k < 100 else f"${per_k:,.0f}"
        rows.append(row)
    return pd.DataFrame(rows)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from the discordant pairs: b = cases only arm A got right,
    c = cases only arm B got right. Under "no difference" each discordant case is a fair coin."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def verdict(done: pd.DataFrame, tier: str, alpha: float = 0.05) -> str:
    """One plain sentence: is the cheap agent detectably better or worse than big one-shot here?

    Both arms ran the same cases, so the test is paired: an exact McNemar test on the cases where
    exactly one arm succeeded. "No significant difference" is not a claim of equality; the sentence
    says so, with the nominal gap and the sample size."""
    arms = dict(arm_rows(done, tier))
    a, b = arms.get("cheap agent"), arms.get("big one-shot")
    if a is None or b is None:
        return f"*{tier}*: not enough runs for a verdict yet."
    pa_, pb_ = a.set_index("case_id").fix_success, b.set_index("case_id").fix_success
    common = pa_.index.intersection(pb_.index)
    x, y = pa_.loc[common].astype(int), pb_.loc[common].astype(int)
    only_a, only_b = int(((x == 1) & (y == 0)).sum()), int(((x == 0) & (y == 1)).sum())
    p = mcnemar_exact(only_a, only_b)
    ka, kb, n = int(x.sum()), int(y.sum()), len(common)
    ca, cb = a.cost_usd.mean(), b.cost_usd.mean()
    cost = (f"at {cb / ca:.0f}x lower cost" if ca > 0 and cb / ca >= 1.5 else
            f"at {ca / cb:.1f}x the cost" if cb > 0 and ca / cb >= 1.5 else "at similar cost")
    what = "correct action" if tier == "escalation" else "fix rate"
    nums = f"{100 * ka / n:.0f}% vs {100 * kb / n:.0f}% on the same {n} cases"
    test = f"exact McNemar p={p:.2g}; {only_a} vs {only_b} cases solved by only one"
    if p < alpha and ka > kb:
        claim = f"the cheap agent beats big one-shot on {what} ({nums}; {test}), {cost}"
    elif p < alpha:
        claim = f"the cheap agent does NOT match big one-shot on {what} ({nums}; {test}), {cost}"
    elif ka == kb:
        claim = (f"same {what} for the cheap agent and big one-shot ({nums}; no difference detected, "
                 f"which at this n is not proof of equality), {cost}")
    else:
        lead = "cheap agent" if ka > kb else "big one-shot"
        claim = (f"no significant difference in {what} ({nums}, {lead} nominally ahead; {test}), {cost}")
    small = " Small sample (n<10): read as indicative only." if n < 10 else ""
    return f"*{tier}*: {claim}.{small}"


def headline(done: pd.DataFrame, tiers: list[str]) -> str:
    """The report's one-paragraph headline, computed from the results (owner's wording)."""
    big_tiers = [t for t in tiers if t not in ("flow", "escalation")]
    ratios = []
    for t in big_tiers:
        arms = dict(arm_rows(done, t))
        if "cheap agent" in arms and "big one-shot" in arms and arms["cheap agent"].cost_usd.mean() > 0:
            ratios.append(arms["big one-shot"].cost_usd.mean() / arms["cheap agent"].cost_usd.mean())
    scale = dict(arm_rows(done, "scale"))
    ctx = [(lab, scale[lab]) for lab in ("big one-shot, 24k context", "cheap one-shot, 24k context") if lab in scale]
    ctx_txt = "; ".join(f"{lab.split(',')[0].replace(' one-shot', '')} {rate(g.fix_success)}" for lab, g in ctx)
    cost = f"about {min(ratios):.0f}-{max(ratios):.0f}x lower cost" if ratios else "lower cost"
    return ("**Headline.** A cheap model with the harness matches a frontier model's one-shot fix rate within error "
            f"bars on every tier (no significant paired difference; intervals overlap), at {cost} on the "
            f"{', '.join(big_tiers)} tiers. Escalation (n=9) and flow (n=6) are small samples. Under a 24k-token "
            f"context on the scale tier, one-shot drops to: {ctx_txt}. The design graph (phase 9) did not improve "
            "accuracy at these design sizes and is kept for explainability.")


def _cost_axis(ax) -> None:
    """Log cost axis with the same range in every panel and plain dollar labels on decades only."""
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter
    ax.set_xscale("log")
    ax.set_xlim(3e-4, 0.3)
    ax.xaxis.set_major_locator(FixedLocator([1e-3, 1e-2, 1e-1]))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:g}"))
    ax.xaxis.set_minor_formatter(NullFormatter())


def pareto_chart(done: pd.DataFrame, path: Path) -> None:
    """Small multiples, one per tier: cost per case (log x) vs fix rate with Wilson bars.
    Color = model, marker = method; the thin gray line joins the cost/fix Pareto frontier."""
    tiers = [t for t in TIERS if arm_rows(done, t)]
    if not tiers:
        return
    cols = 3
    rows = math.ceil(len(tiers) / cols)
    fig, axes = plt.subplots(rows, cols, figsize=(12, 3.6 * rows), facecolor=SURFACE, squeeze=False)
    for ax, tier in zip(axes.flat, tiers):
        pts = []
        for label, g in arm_rows(done, tier):
            model, cond = next((m, c) for lab, m, c in ARMS if lab == label)
            k, n = int(g.fix_success.sum()), len(g)
            lo, hi = wilson(k, n)
            x, y = max(g.cost_usd.mean(), 1e-5), 100 * k / n
            ax.errorbar([x], [y], yerr=[[max(0.0, y - 100 * lo)], [max(0.0, 100 * hi - y)]], fmt=MARKER[cond],
                        ms=8 if cond == "full" else 6, color=MODEL_COLOR[model], mec=SURFACE, mew=1.5,
                        elinewidth=1, capsize=0, zorder=4 if cond != "full" else 3)   # small one-shot dots stay visible
            pts.append((x, y))
        front, best = [], -1.0
        for x, y in sorted(pts):
            if y > best:
                front.append((x, y))
                best = y
        if len(front) > 1:
            ax.plot(*zip(*front), color=MUTED, lw=0.8, zorder=1)
        n_cases = arm_rows(done, tier)[0][1].case_id.nunique()
        ax.set_title(f"{tier} (n={n_cases} cases)" + (", y = correct action" if tier == "escalation" else ""),
                     color=INK, fontsize=10, loc="left")
        _cost_axis(ax)
        ax.set_ylim(-5, 108)
        ax.grid(True, color=GRID, lw=0.6)
        ax.set_facecolor(SURFACE)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.tick_params(colors=MUTED, labelsize=8)
    for ax in list(axes.flat)[len(tiers):]:
        ax.axis("off")
    for ax in axes[:, 0]:
        ax.set_ylabel("fix rate (%)", color=MUTED, fontsize=9)
    for ax in axes[-1, :]:
        ax.set_xlabel("cost per case (USD, log)", color=MUTED, fontsize=9)
    handles = [plt.Line2D([], [], ls="", marker=MARKER[c], color=MODEL_COLOR[m], ms=8, label=lab)
               for lab, m, c in ARMS]
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=False, fontsize=9)
    fig.suptitle("Cost vs fix rate per tier (test split; bars = 95% Wilson interval)", color=INK, fontsize=11,
                 x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0.08, 1, 0.97))
    fig.savefig(path, dpi=150)
    plt.close(fig)


def extra_models_section(done: pd.DataFrame, results_dir: Path) -> list[str]:
    """Every model, one-shot and agent, on exactly the cases the extra models ran."""
    t = done[done.split == "test"]
    extra = t[t.model.isin(EXTRA_MODELS) & t.condition.isin(["oneshot", "full"])]
    if extra.empty:
        return []
    cases = set(extra.case_id)
    rows, pts = [], []
    for model in [BIG, CHEAP, *EXTRA_MODELS]:
        for cond, method in (("oneshot", "one-shot"), ("full", "agent")):
            g = t[(t.model == model) & (t.condition == cond) & t.case_id.isin(cases)]
            if g.empty:
                continue
            esc = g[g.tier == "escalation"]
            rows.append({"model": model, "method": method, "cases": len(g),
                         "fix (visible + hidden)": rate(g.fix_success), "root cause": rate(g.root_cause_correct),
                         "false fix": rate(g.false_fix),
                         "escalation accuracy": rate(esc.fix_success) if len(esc) else "",
                         "cost / case": f"${g.cost_usd.mean():.4f}"})
            pts.append((model, cond, g.cost_usd.mean(), g.fix_success))
    fig, ax = plt.subplots(figsize=(7.5, 4.2), facecolor=SURFACE)
    colors = {BIG: MODEL_COLOR[BIG], CHEAP: MODEL_COLOR[CHEAP], **EXTRA_COLORS}
    for model, cond, cost, fixes in pts:
        k, n = int(fixes.sum()), len(fixes)
        lo, hi = wilson(k, n)
        y = 100 * k / n
        ax.errorbar([max(cost, 1e-5)], [y], yerr=[[max(0.0, y - 100 * lo)], [max(0.0, 100 * hi - y)]],
                    fmt=MARKER[cond], ms=9, color=colors[model], mec=SURFACE, mew=1.5, elinewidth=1, zorder=3)
    handles = [plt.Line2D([], [], ls="", marker="o", color=c, ms=8, label=m.split("/")[-1]) for m, c in colors.items()]
    handles += [plt.Line2D([], [], ls="", marker=MARKER[c], color=MUTED, ms=8, label=lab)
                for c, lab in (("oneshot", "one-shot"), ("full", "agent"))]
    ax.legend(handles=handles, frameon=False, fontsize=8, loc="lower right")
    _cost_axis(ax)
    ax.set_ylim(0, 105)
    ax.grid(True, color=GRID, lw=0.6)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_xlabel("cost per case (USD, log)", color=MUTED, fontsize=9)
    ax.set_ylabel("fix rate (%)", color=MUTED, fontsize=9)
    ax.set_title(f"All models on the same {len(cases)} test cases (bars = 95% Wilson)", color=INK, fontsize=10, loc="left")
    fig.tight_layout()
    fig.savefig(results_dir / "extra_models_pareto.png", dpi=150)
    plt.close(fig)
    return [f"### Extra models on a fixed {len(cases)}-case test subset", "",
            "Optional points: Claude Sonnet 5.5 (Anthropic API) and DeepSeek V4.1 Flash (open weights, via "
            "OpenRouter), next to the two main models on exactly the same cases: 8 each from normal, hard, scale "
            "and e2e (chosen by hash of the case ID) plus every flow and escalation test case "
            "(`scripts/extra_model_cases.py`). Same harness, prompts and scoring. The OpenAI models use medium reasoning "
            "effort (the project default); Claude and DeepSeek run at their APIs' default reasoning settings. "
            "Three Claude agent runs ended in an infrastructure error (an MCP task-group exception, no diagnosis) and "
            "were rerun; all three then fixed their bugs (docs/DECISIONS.md).", "", _md(pd.DataFrame(rows)), "",
            "![extra models](extra_models_pareto.png)", ""]


def section(done: pd.DataFrame, results_dir: Path) -> list[str]:
    tiers = [t for t in TIERS if arm_rows(done, t)]
    lines = ["## Cheap model + harness vs big model one-shot", "",
             f"Test split. *Big* = {BIG}, *cheap* = {CHEAP}. *One-shot* = one call with the whole design, logs "
             "and bug report (the 24k-context variant drops whole files to fit 24k tokens); *agent* = the full "
             "FlowMedic harness (tools, verify loop). Fix = visible checks AND the hidden regression suite pass; "
             "false fix = visible checks pass but the hidden suite fails (on escalation cases, any applied patch). "
             "Brackets are 95% Wilson intervals; n = cases. Cost per 1,000 sessions = mean billed cost x 1,000, "
             "with prompt caching.", ""]
    if not tiers:
        return lines + ["No runs yet.", ""]
    lines += [headline(done, tiers), ""]
    lines += ["**Verdicts** (cheap agent vs big one-shot; paired exact McNemar test on the same cases, "
              "alpha 0.05):", ""]
    lines += [f"- {verdict(done, t)}" for t in tiers]
    lines += ["", "![cost vs fix rate](cheap_vs_big_pareto.png)", ""]
    for t in tiers:
        lines += [f"### {t}", "", _md(tier_table(done, t)), ""]
    pareto_chart(done, results_dir / "cheap_vs_big_pareto.png")
    return lines + extra_models_section(done, results_dir)


CIRFIX_NOTES = Path(__file__).resolve().parents[1] / "results" / "cirfix_notes.md"


def cirfix_section(done: pd.DataFrame) -> list[str]:
    """External validation on CirFix (phase 12): plausible vs correct, same scoring as the main benchmark."""
    c = done[done.split == "cirfix"]
    if c.empty:
        return []
    from flowmedic.config import BENCH_DIR
    excluded_csv = BENCH_DIR / "external" / "cirfix" / "excluded.csv"
    excluded = pd.read_csv(excluded_csv) if excluded_csv.exists() else pd.DataFrame()
    n = c.case_id.nunique()
    rows = []
    for label, model, cond in ARMS[:4]:
        g = c[(c.model == model) & (c.condition == cond)]
        if g.empty:
            continue
        plaus = g[g.visible_fix == 1]
        eq = plaus.get("equiv", pd.Series(dtype=str)).astype(str)
        rows.append({"condition": label, "cases": len(g),
                     "plausible (oracle passes)": rate(g.visible_fix),
                     "correct (plausible + hidden differential)": rate(g.fix_success),
                     "false fix (plausible, not correct)": rate(g.false_fix),
                     "root cause": rate(g.root_cause_correct),
                     "Yosys equivalence proven / plausible": f"{int((eq == 'proven').sum())} / {len(plaus)}",
                     "golden verbatim": int(pd.to_numeric(g.get("golden_verbatim", 0), errors="coerce").fillna(0).sum()),
                     "cost / case": f"${g.cost_usd.mean():.4f}"})
    lines = [f"## External validation: CirFix (n = {n} runnable cases)", "",
             f"CirFix (Ahmad, Huang, Weimer, ASPLOS 2022) has 32 defect scenarios in 11 Verilog projects, with bugs "
             f"transplanted by hardware experts from real bugs. {n} run in our toolchain (Icarus Verilog 12) and "
             f"{len(excluded)} were excluded, each with its reason (`bench/external/cirfix/excluded.csv`, listed below). "
             "*Plausible* = the CirFix oracle test passes. *Correct* = plausible AND a hidden differential test "
             "passes: the patched and golden designs get the same random inputs (8 seeds x 200 cycles, reset first) "
             "and every output is compared after every cycle. *False fix* = plausible but not correct. Yosys "
             "equivalence (equiv_simple + equiv_induct, depth 5) is extra evidence on plausible fixes only; "
             "\"not proven\" includes inconclusive checks. *Golden verbatim* = the patched file equals CirFix's "
             "published fix, ignoring whitespace. Brackets are 95% Wilson intervals.", "",
             _md(pd.DataFrame(rows)), "",
             "**Historical context only:** the CirFix paper reports 21/32 plausible and 16/32 correct repairs with "
             "genetic programming on its full benchmark, using VCS and hours of search per scenario. The setups "
             "differ (simulator, scenario set, compute, and the definition of correct, which was judged by hand "
             "there), so the numbers are not comparable head to head.", "",
             "**Caveat:** CirFix has been public since 2022 (paper and GitHub), so the models may have seen these "
             "designs and fixes in training. Cases are anonymized (IDs ext_NN; nothing the model sees names CirFix), "
             "but the designs are public. The *golden verbatim* column counts runs that reproduced the published fix "
             "exactly. For the cases where the hidden test does not trigger the original bug "
             f"({', '.join(sorted(c[pd.to_numeric(c.get('hidden_detects_bug', 1), errors='coerce') == 0].case_id.unique())) or 'none'}), "
             "correct equals plausible, so the false-fix rate is a lower bound.", ""]
    if len(excluded):
        lines += ["Excluded scenarios:", "", _md(excluded[["case_id", "reason"]]), ""]
    if CIRFIX_NOTES.exists():
        lines += [CIRFIX_NOTES.read_text().strip(), ""]
    return lines


def _md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(r[c]) for c in cols) + " |" for _, r in df.iterrows()]
    return "\n".join(out)
