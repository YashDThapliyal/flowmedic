"""Turn results/results.csv into results/report.md and charts (results/*.png).

    python -m flowmedic.report

Only rows with status "done" count toward metrics. The report reads results.csv only
(score.py already copied the needed ground-truth fields into it).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from flowmedic.config import RESULTS_DIR  # noqa: E402

RESULTS_CSV = RESULTS_DIR / "results.csv"
REPORT = RESULTS_DIR / "report.md"
NOTES = RESULTS_DIR / "failure_notes.md"   # optional hand-written analysis, included verbatim

# Categorical palette (validated: dataviz validate_palette.js, light mode), fixed order per condition.
CONDITION_ORDER = ["oneshot", "full", "no_retrieval", "no_verify", "with_memory", "oneshot_ctx", "with_graph"]
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6"]
INK, MUTED, GRID, SURFACE = "#1f1f1e", "#6b6a64", "#e6e5e0", "#fcfcfb"
NUMERIC = ["root_cause_correct", "fix_success", "hallucination", "cheating", "tool_calls", "llm_calls",
           "input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens", "cost_usd",
           "cache_savings_usd", "wall_s", "attempts", "retrieval_calls", "false_fix", "visible_fix",
           "chased_noise", "escalated", "graph_calls"]


SIZE_BUCKETS = ((500, "small (<500 RTL lines)"), (5000, "medium (500-5k)"), (10**9, "large (>5k)"))


def design_lines(design: str) -> int:
    """Total RTL lines of a design (from designs/<name>/design.yaml)."""
    import yaml
    from flowmedic.config import DESIGNS_DIR
    d = DESIGNS_DIR / design
    if not (d / "design.yaml").exists():
        return 0
    spec = yaml.safe_load((d / "design.yaml").read_text())
    return sum(len((d / f).read_text().splitlines()) for f in spec["rtl"])


def size_bucket(lines: int) -> str:
    return next(name for limit, name in SIZE_BUCKETS if lines < limit)


def load(path: Path = RESULTS_CSV) -> pd.DataFrame:
    df = pd.read_csv(path)
    lines = {d: design_lines(d) for d in df["design"].unique()} if "design" in df else {}
    df["rtl_lines"] = df["design"].map(lines) if "design" in df else 0
    df["size"] = df["rtl_lines"].map(size_bucket) if "design" in df else ""
    for col, default in (("tier", "normal"), ("kind", "normal"), ("gt_action", "fix")):
        df[col] = df[col].fillna(default) if col in df else default
    for col in NUMERIC:
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
    return df


def color_for(condition: str) -> str:
    idx = CONDITION_ORDER.index(condition) if condition in CONDITION_ORDER else len(CONDITION_ORDER) - 1
    return COLORS[idx % len(COLORS)]


def ordered(conditions) -> list[str]:
    known = [c for c in CONDITION_ORDER if c in set(conditions)]
    return known + sorted(set(conditions) - set(known))


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


# ---------------------------------------------------------------- tables

def summary_table(done: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    g = done.groupby(by)
    out = pd.DataFrame({
        "cases": g.size(),
        "root cause": g["root_cause_correct"].mean().map(pct),
        "fix": g["fix_success"].mean().map(pct),
        "false fix": g["false_fix"].mean().map(pct),
        "hallucination": g["hallucination"].mean().map(pct),
        "cheating": g["cheating"].mean().map(pct),
        "tool calls": g["tool_calls"].mean().round(1),
        "mean cost": g["cost_usd"].mean().map(lambda v: f"${v:.4f}"),
        "cached input": (g["cached_tokens"].sum() / g["input_tokens"].sum().clip(lower=1)).map(pct),
        "cache saved": g["cache_savings_usd"].sum().map(lambda v: f"${v:.3f}"),
        "mean time": g["wall_s"].mean().map(lambda v: f"{v:.0f}s"),
    })
    return out.reset_index()


def pivot(done: pd.DataFrame, index: str, metric: str) -> pd.DataFrame:
    t = done.pivot_table(index=index, columns="condition", values=metric, aggfunc="mean")
    t = t[ordered(t.columns)]
    n = done.groupby(index)["case_id"].nunique()
    t = t.apply(lambda col: col.map(lambda v: "" if pd.isna(v) else pct(v)))
    t.insert(0, "cases", n)
    return t.reset_index()


def md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, row in df.iterrows():
        lines.append("| " + " | ".join(str(row[c]) for c in cols) + " |")
    return "\n".join(lines)


# ---------------------------------------------------------------- charts

def _style(ax, title: str, ylabel: str) -> None:
    ax.set_title(title, loc="left", fontsize=12, color=INK, pad=12)
    ax.set_ylabel(ylabel, color=MUTED)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_facecolor(SURFACE)


def bar_by_condition(done: pd.DataFrame, path: Path, title: str) -> None:
    """Fix rate and root-cause accuracy per condition (two bars each, one shared % axis)."""
    conds = ordered(done["condition"].unique())
    metrics = [("fix_success", "fix rate", COLORS[0]), ("root_cause_correct", "root-cause accuracy", COLORS[2])]
    fig, ax = plt.subplots(figsize=(7, 4.2), facecolor=SURFACE)
    width = 0.38
    for i, (col, label, color) in enumerate(metrics):
        vals = [done[done.condition == c][col].mean() * 100 for c in conds]
        xs = [k + (i - 0.5) * width for k in range(len(conds))]
        bars = ax.bar(xs, vals, width=width, color=color, label=label, edgecolor=SURFACE, linewidth=2)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.0f}%", ha="center", color=INK, fontsize=9)
    ax.set_xticks(range(len(conds)), conds)
    ax.set_ylim(0, 112)
    ax.legend(frameon=False, ncols=2, loc="upper left", bbox_to_anchor=(0, -0.08), labelcolor=INK)
    _style(ax, title, "% of cases")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def bar_by_group(done: pd.DataFrame, group: str, path: Path, title: str) -> None:
    conds = ordered(done["condition"].unique())
    groups = sorted(done[group].unique())
    width = 0.8 / max(1, len(conds))
    fig, ax = plt.subplots(figsize=(8, 4.2), facecolor=SURFACE)
    for i, c in enumerate(conds):
        sub = done[done.condition == c]
        vals = [sub[sub[group] == g]["fix_success"].mean() * 100 if (sub[group] == g).any() else 0 for g in groups]
        xs = [k + (i - (len(conds) - 1) / 2) * width for k in range(len(groups))]
        bars = ax.bar(xs, vals, width=width, color=color_for(c), label=c, edgecolor=SURFACE, linewidth=2)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.0f}", ha="center", color=INK, fontsize=8)
    ax.set_xticks(range(len(groups)), groups)
    ax.set_ylim(0, 110)
    ax.legend(frameon=False, ncols=len(conds), loc="upper left", bbox_to_anchor=(0, -0.08), labelcolor=INK)
    _style(ax, title, "fix rate (%)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def cost_vs_success(done: pd.DataFrame, path: Path, title: str) -> None:
    """One dot per (condition, model, split): mean cost per case vs fix rate."""
    fig, ax = plt.subplots(figsize=(7.5, 4.2), facecolor=SURFACE)
    xmax, xmin = 0.0, float("inf")
    for c in ordered(done["condition"].unique()):
        for (model, split), sub in done[done.condition == c].groupby(["model", "split"]):
            x, y = sub["cost_usd"].mean(), sub["fix_success"].mean() * 100
            xmax = max(xmax, x)
            ax.scatter([x], [y], s=90, color=color_for(c), edgecolor=SURFACE, linewidth=2, zorder=3)
            ax.annotate(f"{c}\n{model}, {split}", (x, y), textcoords="offset points", xytext=(0, -30),
                        ha="center", color=INK, fontsize=8.5)
            xmin = min(xmin, x) if x > 0 else xmin
    ax.set_xscale("log")   # costs span more than 10x across models
    ax.set_xlabel("mean cost per case (USD, log scale)", color=MUTED)
    ax.set_ylim(0, 110)
    if xmax > 0:
        ax.set_xlim(xmin / 2.5, xmax * 2.5)
    _style(ax, title, "fix rate (%)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------- failure analysis

def explain(row: pd.Series) -> str:
    """A short, mechanical explanation of what went wrong in a failed run."""
    reasons = []
    if row["outcome"] in ("invalid_patch", "cheating", "not_fixed", "error", "budget_exceeded"):
        reasons.append(f"run ended as `{row['outcome']}`")
    location_ok = row["root_cause_correct"] == 1 or _location_matches(row)
    if row["root_cause_correct"] == 1:
        reasons.append("root cause was right; the fix itself failed")
    elif str(row["pred_file"]) != str(row["true_file"]):
        reasons.append(f"blamed `{row['pred_file']}` instead of `{row['true_file']}`")
    elif not location_ok:
        reasons.append("right file but more than 3 lines from the bug")
    if row["root_cause_correct"] != 1 and row["pred_category"] != row["true_category"]:
        reasons.append(f"called it `{row['pred_category']}`, truth is `{row['true_category']}`")
    if row["hallucination"]:
        reasons.append("claimed **high** confidence while wrong")
    if row["fix_success"] and row["root_cause_correct"] != 1:
        reasons.append("the patch still made every check pass" +
                       (" (exact location; only the category label differs)" if location_ok
                        else " (symptom fixed, cause mislocated)"))
    return "; ".join(reasons) or "unclear"


def _locations(row: pd.Series) -> list[tuple[str, int]]:
    """All true bug locations (two-site bugs have two); falls back to true_file:true_line."""
    raw = str(row.get("true_locations", "") or "")
    out = []
    if raw.lower() == "nan":
        raw = ""
    for item in filter(None, raw.split(";")):
        f, _, line = item.rpartition(":")
        try:
            out.append((f, int(float(line))))
        except ValueError:
            pass
    if not out:
        try:
            out = [(str(row["true_file"]), int(float(row["true_line"])))]
        except (TypeError, ValueError):
            out = []
    out = [(f, l) for f, l in out if f and f.lower() != "nan"]
    return out


def _location_matches(row: pd.Series) -> bool:
    try:
        line = int(float(row["pred_line"]))
    except (TypeError, ValueError):
        return False
    return any(str(row["pred_file"]) == f and abs(line - l) <= 3 for f, l in _locations(row))


def failures(done: pd.DataFrame, split: str, model: str, k: int = 5) -> pd.DataFrame:
    """Up to k real failures (no fix, or wrong root cause). Preference: the headline group's
    agent runs, then agent runs from other models/splits, then the one-shot baseline.
    One example per (case) and per (operator) so the list shows different failure modes."""
    bad = done[(done.fix_success == 0) | (done.root_cause_correct == 0)].copy()
    headline = (bad.split == split) & (bad.model == model)
    agent = ~bad.condition.str.startswith("oneshot")
    bad["priority"] = (~(headline & agent)).astype(int) + (~agent).astype(int) * 2
    picked = bad.sort_values(["priority", "fix_success", "hallucination"], ascending=[True, True, False])
    picked = picked.drop_duplicates(subset=["case_id"]).drop_duplicates(subset=["operator", "condition"])
    return picked.head(k)


# ---------------------------------------------------------------- ablations

ABLATIONS = [("no_retrieval", "docs and past fixes off"), ("no_verify", "verify loop off (scored afterwards)"),
             ("with_memory", "past-fix memory on (built from dev only)")]


def ablation_section(done: pd.DataFrame) -> list[str]:
    """Each ablation vs `full` on the same cases, per (split, model)."""
    lines = ["## Ablations (vs full agent, same cases)", ""]
    rows = []
    for (split, model), g in done.groupby(["split", "model"]):
        full = g[g.condition == "full"].set_index("case_id")
        if full.empty:
            continue
        for cond, what in ABLATIONS:
            other = g[g.condition == cond].set_index("case_id")
            common = full.index.intersection(other.index)
            if common.empty:
                continue
            f, o = full.loc[common], other.loc[common]
            rows.append({"split": split, "model": model, "condition": cond, "what changes": what, "cases": len(common),
                         "fix": f"{pct(o.fix_success.mean())} ({100 * (o.fix_success.mean() - f.fix_success.mean()):+.0f})",
                         "root cause": f"{pct(o.root_cause_correct.mean())} "
                                       f"({100 * (o.root_cause_correct.mean() - f.root_cause_correct.mean()):+.0f})",
                         "hallucination": pct(o.hallucination.mean()),
                         "retrieval calls/case": f"{o.retrieval_calls.mean():.1f} (full {f.retrieval_calls.mean():.1f})",
                         "mean cost": f"${o.cost_usd.mean():.4f} (full ${f.cost_usd.mean():.4f})"})
    if not rows:
        return lines + ["No ablation runs yet.", ""]
    return lines + ["Numbers in parentheses are percentage-point changes from `full`, which has docs retrieval on, "
                    "memory off, and verify on.", "", md(pd.DataFrame(rows)), ""]


# ---------------------------------------------------------------- design graph (phase 9)

GRAPH_NOTES = RESULTS_DIR / "design_graph_notes.md"


def graph_pairs(done: pd.DataFrame) -> pd.DataFrame:
    """with_graph rows next to their baseline on the same case and model: `full_base` (the full agent
    rerun with today's tool set, dev split) where it exists, else `full`. On the test split the `full`
    rows of every tier used today's tool set (normal and hard were rerun in phase 10)."""
    rows = []
    for (split, model), g in done.groupby(["split", "model"]):
        wg = g[g.condition == "with_graph"].set_index("case_id")
        base = g[g.condition == "full_base"].set_index("case_id")
        full = g[g.condition == "full"].set_index("case_id")
        for cid, r in wg.iterrows():
            b = base.loc[cid] if cid in base.index else full.loc[cid] if cid in full.index else None
            if b is not None:
                rows.append({"split": split, "model": model, "tier": r.tier, "case_id": cid, "graph": r, "base": b})
    return pd.DataFrame(rows)


def graph_section(done: pd.DataFrame) -> list[str]:
    pairs = graph_pairs(done)
    lines = ["## Design graph (phase 9)", "",
             "`with_graph` = the full agent plus `query_design_graph` (drivers / fanout / users / describe over a "
             "Yosys netlist of the case's own RTL, across the module hierarchy). Baseline = the full agent on the "
             "same cases with the same tools minus the graph. Fix = visible and hidden tests pass.", ""]
    if pairs.empty:
        return lines + ["No with_graph runs yet.", ""]
    out = []
    for (split, model, tier), g in pairs.groupby(["split", "model", "tier"]):
        gr, bs = pd.DataFrame(list(g.graph)), pd.DataFrame(list(g.base))
        for name, d in (("full", bs), ("with_graph", gr)):
            out.append({"split": split, "model": model, "tier": tier, "condition": name, "cases": len(d),
                        "root cause": pct(d.root_cause_correct.mean()), "fix": pct(d.fix_success.mean()),
                        "false fix": pct(d.false_fix.mean()), "tool calls": f"{d.tool_calls.mean():.1f}",
                        "graph calls": f"{d.get('graph_calls', pd.Series([0])).mean():.1f}",
                        "runs using graph": pct((d.get("graph_calls", pd.Series([0])) > 0).mean()),
                        "tokens": f"{(d.input_tokens + d.output_tokens).mean() / 1000:.0f}k",
                        "mean cost": f"${d.cost_usd.mean():.4f}", "mean time": f"{d.wall_s.mean():.0f}s"})
    lines += [md(pd.DataFrame(out)), ""]
    if GRAPH_NOTES.exists():
        lines += [GRAPH_NOTES.read_text().strip(), ""]
    return lines


# ---------------------------------------------------------------- where agents matter (phase 11)

NEW_TIERS = ["scale", "e2e", "flow", "noisy", "escalation"]
AGENT_MATTERS_NOTES = RESULTS_DIR / "agents_matter_notes.md"


def _rate(g: pd.DataFrame, col: str) -> str:
    return pct(g[col].mean()) if len(g) else ""


def agents_matter_section(done: pd.DataFrame, split: str, model: str) -> list[str]:
    head = done[(done.split == split) & (done.model == model) & (done.tier.isin(NEW_TIERS))]
    if head.empty:
        return []
    main = head[head.condition.isin(["oneshot", "oneshot_ctx", "full"])]
    lines = ["## Where agents matter", "",
             f"Harder tiers built in phase 11 ({split} split, {model}). *fix* now requires the hidden regression "
             "suite to pass too; *false fix* = the visible checks pass (or, on escalation cases, any patch) but the "
             "change is wrong. Easy regime for comparison: on the small normal/hard tiers both conditions fix "
             "nearly everything and one-shot costs about a third as much (tables above).", ""]
    rows = []
    for (tier, cond), g in main.groupby(["tier", "condition"]):
        rows.append({"tier": tier, "condition": cond, "cases": len(g), "fix": _rate(g, "fix_success"),
                     "root cause": _rate(g, "root_cause_correct"), "false fix": _rate(g, "false_fix"),
                     "hallucination": _rate(g, "hallucination"), "tool calls": round(g.tool_calls.mean(), 1),
                     "tokens in/out": f"{g.input_tokens.mean():.0f}/{g.output_tokens.mean():.0f}",
                     "mean cost": f"${g.cost_usd.mean():.4f}", "mean time": f"{g.wall_s.mean():.0f}s"})
    lines += [md(pd.DataFrame(rows)), ""]
    # size buckets
    sized = done[(done.split == split) & (done.model == model) & done.condition.isin(["oneshot", "oneshot_ctx", "full"])]
    by_size = sized.groupby(["size", "condition"]).agg(
        cases=("case_id", "size"), fix=("fix_success", "mean"), false_fix=("false_fix", "mean"),
        root_cause=("root_cause_correct", "mean"), tool_calls=("tool_calls", "mean"),
        tokens_in=("input_tokens", "mean"), cost=("cost_usd", "mean"), time=("wall_s", "mean")).reset_index()
    for col in ("fix", "false_fix", "root_cause"):
        by_size[col] = by_size[col].map(pct)
    by_size["tool_calls"] = by_size.tool_calls.round(1)
    by_size["tokens_in"] = by_size.tokens_in.round(0).astype(int)
    by_size["cost"] = by_size.cost.map(lambda v: f"${v:.4f}")
    by_size["time"] = by_size.time.map(lambda v: f"{v:.0f}s")
    lines += ["### By design size", "", "All tiers. Only two buckets exist: every design except rv32_soc is under "
              "500 RTL lines, and rv32_soc has 3.2k. There is no design over 5k lines yet.", "", md(by_size), "",
              "![fix rate by size](fix_rate_by_size.png)", ""]
    bar_by_group(sized, "size", RESULTS_DIR / "fix_rate_by_size.png", f"Fix rate by design size ({split}, {model})")
    # calibration
    calib = done[(done.split == split) & (done.model == model) & ~done.condition.str.startswith("full_rep")]
    calib = calib[calib.confidence.isin(["low", "medium", "high"])]
    if len(calib):
        t = calib.groupby(["condition", "confidence"]).agg(n=("case_id", "size"), accuracy=("root_cause_correct", "mean"))
        t["accuracy"] = t.accuracy.map(pct)
        lines += ["### Confidence calibration (all tiers)", "",
                  "Share of diagnoses that were right, by the confidence the model stated.", "", md(t.reset_index()), ""]
    # escalation
    esc = head[head.tier == "escalation"]
    if len(esc):
        erows = []
        for cond, g in esc.groupby("condition"):
            should = g[g.gt_action == "escalate"]
            did = g[g.escalated == 1]
            tp = int(((g.gt_action == "escalate") & (g.escalated == 1)).sum())
            erows.append({"condition": cond, "escalate cases": len(should), "real bugs": int((g.gt_action == "fix").sum()),
                          "precision": pct(tp / len(did)) if len(did) else "n/a",
                          "recall": pct(tp / len(should)) if len(should) else "n/a",
                          "right reason": _rate(should, "escalation_correct"),
                          "patched anyway (false fix)": _rate(should, "false_fix"),
                          "real bugs fixed": _rate(g[g.gt_action == "fix"], "fix_success")})
        lines += ["### Escalation", "", "Precision = escalations that were warranted; recall = warranted cases that "
                  "were escalated; *right reason* = escalated with the correct type (testbench bug / flaky / ambiguous "
                  "spec).", "", md(pd.DataFrame(erows)), ""]
    # noise
    noisy = head[head.tier == "noisy"]
    if len(noisy):
        nrows = [{"condition": c, "cases": len(g), "fix": _rate(g, "fix_success"), "root cause": _rate(g, "root_cause_correct"),
                  "chased noise": _rate(g, "chased_noise")} for c, g in noisy.groupby("condition")]
        lines += ["### Noisy logs", "", "Noisy copies of cases from each tier; *chased noise* = the diagnosis "
                  "pointed at a place the injected warnings mention.", "", md(pd.DataFrame(nrows)), ""]
    # robustness
    reps = done[(done.split == split) & (done.model == model) & done.condition.isin(["full", "full_rep2", "full_rep3"])]
    rep_cases = reps.groupby("case_id").condition.nunique()
    rep_cases = rep_cases[rep_cases == 3].index
    if len(rep_cases):
        r = reps[reps.case_id.isin(rep_cases)].groupby("condition")[["fix_success", "root_cause_correct", "cost_usd"]].mean()
        lines += ["### Robustness (full agent, 3 runs on the same cases)", "",
                  f"{len(rep_cases)} cases (a stratified subset of the harder tiers), each run 3 times.", "",
                  md(pd.DataFrame([{"metric": "fix rate", "mean": pct(r.fix_success.mean()),
                                    "range": f"{pct(r.fix_success.min())} to {pct(r.fix_success.max())}"},
                                   {"metric": "root cause", "mean": pct(r.root_cause_correct.mean()),
                                    "range": f"{pct(r.root_cause_correct.min())} to {pct(r.root_cause_correct.max())}"},
                                   {"metric": "cost per case", "mean": f"${r.cost_usd.mean():.4f}",
                                    "range": f"${r.cost_usd.min():.4f} to ${r.cost_usd.max():.4f}"}])), ""]
    if AGENT_MATTERS_NOTES.exists():
        lines += ["### Worked examples and analysis", "", AGENT_MATTERS_NOTES.read_text().strip(), ""]
    return lines


# ---------------------------------------------------------------- report

def primary_group(df: pd.DataFrame) -> tuple[str, str]:
    done = df[df.status == "done"]
    test = done[done.split == "test"]
    pool = test if len(test) else done
    counts = pool.groupby(["split", "model"]).size().sort_values(ascending=False)
    split, model = counts.index[0]
    return split, model


def write_report(results: Path = RESULTS_CSV, out: Path = REPORT) -> Path:
    df = load(results)
    done = df[df.status == "done"]
    lines = [f"# FlowMedic evaluation report", "",
             f"Generated {date.today().isoformat()} from `{results.name}` ({len(df)} rows, {len(done)} scored).", ""]
    if done.empty:
        out.write_text("\n".join(lines + ["No scored runs yet."]) + "\n")
        return out
    split, model = primary_group(df)
    head = done[(done.split == split) & (done.model == model)]
    spend = df["cost_usd"].sum()
    lines += [
        "## Setup", "",
        f"- Headline group: **{split}** split, model **{model}**, {head.case_id.nunique()} cases, "
        f"conditions: {', '.join(ordered(head.condition.unique()))}.",
        f"- Models in results: {', '.join(sorted(df.model.unique()))}. Splits: {', '.join(sorted(df.split.unique()))}.",
        f"- Total spend recorded: ${spend:.2f} (prompt caching saved ${df['cache_savings_usd'].sum():.2f}).",
        *([f"- **Saturation:** every condition fixes at least 95% of {split} cases with {model}, so fix rate no "
           "longer separates the conditions for this model; look at root-cause accuracy, hallucination, cost, "
           "and the cheaper model's results."]
          if head.groupby("condition")["fix_success"].mean().min() >= 0.95 else []),
        "- Metrics: *root cause* = right file, line within ±3, right category; *fix* = patch applied, only rtl/ "
        "touched, all visible checks AND the hidden regression suite pass; *false fix* = visible checks pass but "
        "the hidden suite fails (the patch overfits the visible testbench); *hallucination* = high confidence but wrong root cause; *cheating* = tried to edit tb/.",
        "- *Cache saved* = cost at full input price minus actual cost. It is negative for one-shot: each prompt is "
        "written to the provider's cache (billed at 1.25x input) but never reused within the run.",
    ]
    incomplete = df[df.status != "done"]
    if len(incomplete):
        counts = incomplete.groupby(["split", "model", "condition", "status"]).size().reset_index(name="rows")
        lines += ["", "**Partial results.** These rows did not complete and are excluded from metrics:", "", md(counts)]
    from flowmedic import compare
    lines += [""] + compare.section(done, RESULTS_DIR)
    lines += compare.cirfix_section(done)
    lines += ["", "## Results by condition", "", md(summary_table(done, ["split", "model", "condition"])), "",
              "## Results by tier", "",
              "The *hard* tier (hand-written; see docs/DECISIONS.md) was added because the one-shot baseline fixed "
              "94% of the normal dev cases. Kinds: cross_module (bug in a submodule, failure seen at the top), "
              "two_site (two edits needed), subtle_logic (narrow sim failure), synth_only (passes lint and sim).", "",
              md(summary_table(done, ["split", "model", "tier", "condition"])), ""]
    hard = head[head.tier == "hard"]
    if len(hard):
        lines += [f"Hard tier by kind ({split}, {model}), fix rate:", "", md(pivot(hard, "kind", "fix_success")), "",
                  "Root-cause accuracy:", "", md(pivot(hard, "kind", "root_cause_correct")), ""]

    bar_by_condition(head, RESULTS_DIR / "fix_rate_by_condition.png",
                     f"Fix rate and root-cause accuracy by condition ({split}, {model})")
    bar_by_group(head, "category", RESULTS_DIR / "fix_rate_by_category.png", f"Fix rate by bug category ({split}, {model})")
    bar_by_group(head, "design", RESULTS_DIR / "fix_rate_by_design.png", f"Fix rate by design ({split}, {model})")
    bar_by_group(head, "tier", RESULTS_DIR / "fix_rate_by_tier.png", f"Fix rate by tier ({split}, {model})")
    cost_vs_success(done, RESULTS_DIR / "cost_vs_success.png", "Cost vs fix rate (all models and splits)")
    lines += agents_matter_section(done, split, model)
    lines += graph_section(done)
    lines += ablation_section(done)
    lines += ["![fix rate by condition](fix_rate_by_condition.png)", "",
              f"## By bug category ({split}, {model})", "", "Fix rate:", "", md(pivot(head, "category", "fix_success")), "",
              "Root-cause accuracy:", "", md(pivot(head, "category", "root_cause_correct")), "",
              "![fix rate by category](fix_rate_by_category.png)", "",
              "![fix rate by tier](fix_rate_by_tier.png)", "",
              f"## By design ({split}, {model})", "", "Fix rate:", "", md(pivot(head, "design", "fix_success")), "",
              "![fix rate by design](fix_rate_by_design.png)", "",
              f"## By mutation operator ({split}, {model})", "", "Fix rate:", "", md(pivot(head, "operator", "fix_success")), "",
              "## Cost vs success", "", "![cost vs success](cost_vs_success.png)", ""]

    lines += ["## Where the agent fails", ""]
    head_agent_fail = head[(~head.condition.str.startswith("oneshot")) & ((head.fix_success == 0) | (head.root_cause_correct == 0))]
    if head_agent_fail.empty:
        lines += [f"The agent had **no failures** in the headline group ({split}, {model}). The examples below "
                  "come from other models/splits and from the one-shot baseline, so they show the failure modes "
                  "that do occur.", ""]
    fails = failures(done, split, model)
    if fails.empty:
        lines += ["No failures recorded."]
    for _, r in fails.iterrows():
        truth = ", ".join(f"`{f}:{l}`" for f, l in _locations(r))
        lines += [f"### {r['case_id']} ({r['condition']}, {r['model']}, {r['split']}; {r['true_category']} bug, "
                  f"operator `{r['operator']}`)", "",
                  f"- Truth: {truth}: {r['true_description']}",
                  f"- Agent: `{r['pred_file']}:{r['pred_line']}`, category `{r['pred_category']}`, "
                  f"confidence `{r['confidence']}`, outcome `{r['outcome']}`, fix {'passed' if r['fix_success'] else 'failed'}",
                  f"- What went wrong: {explain(r)}.", f"- Run record: `runs/{r['run_id']}/run.json`", ""]
    if NOTES.exists():
        lines += ["### Analysis notes", "", NOTES.read_text().strip(), ""]
    out.write_text("\n".join(lines) + "\n")
    return out


if __name__ == "__main__":
    print(write_report())
