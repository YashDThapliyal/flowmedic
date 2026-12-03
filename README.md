<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/banner/banner-dark.png">
  <img alt="FlowMedic: an agent that debugs failing RTL simulations, with an engineer in the loop" src="docs/banner/banner-light.png">
</picture>

# FlowMedic

**An AI agent that debugs failed chip-design runs, with an engineer in the loop, plus a benchmark that measures how reliable it is.**

▶️ **[Watch the demo video](https://youtu.be/P7oAVf2FQ7Q)** (1 min): a real recorded run on the 3.2k-line PicoRV32 SoC, from the failing test to a two-line fix that passes every visible check, then the benchmark results.

When lint, simulation, or synthesis fails on a Verilog design, FlowMedic runs the real EDA tools (Verilator, Icarus Verilog, Yosys), plans an investigation, calls tools to test its hypotheses, and states a root cause with evidence and a confidence level. It then proposes a minimal fix as a diff. An engineer approves or rejects it; on approval the fix lands on a Git branch (`flowmedic/fix-<case>`) and every check is rerun. A 249-case bug benchmark (seven tiers) with hidden ground truth measures fix rate, root-cause accuracy, hallucinated confidence, and cost per bug, against a one-shot baseline and ablations.

**Headline.** A cheap model with the harness (gpt-6-luna agent) matches a frontier model's one-shot fix rate (gpt-6.2-sol, whole design in one call) within error bars on every tier, at about 5-14x lower cost.
- **The test:** 161 test cases across six tiers. A fix counts only if the visible checks and a hidden regression suite both pass. "Within error bars" means a paired exact McNemar test finds no significant difference and the 95% intervals overlap.

  | tier (n) | cheap agent | big one-shot | cost ratio |
  |---|---|---|---|
  | normal (56) | 98% [91-100] | 100% [94-100] | 5x |
  | hard (30) | 100% [89-100] | 100% [89-100] | 8x |
  | scale: 3.2k-line PicoRV32 SoC (30) | 90% [74-97] | 97% [83-99] | 14x (p=0.62) |
  | e2e (30) | 100% [89-100] | 100% [89-100] | 6x |

- **Small samples:** flow (n=6, 100% vs 100%, 27x) and escalation (n=9, 67% vs 56% correct action, 3x).
- **Under a 24k-token context,** one-shot drops to 27% [14-44] (big) and 13% [5-30] (cheap) on the SoC (n=30), while the cheap agent holds 90%.
- **On bugs we didn't plant** (18 runnable CirFix scenarios), the agent's advantage holds:

  | model | one-shot correct | agent correct |
  |---|---|---|
  | gpt-6.2-sol | 72% [49-88] | 94% [74-99] |
  | gpt-6-luna | 28% [12-51] | 83% [61-94] |

- **The design graph** did not improve accuracy at these design sizes (52/52 vs 51/52 fixed); it is kept for explainability.
- Details are in [results/report.md](results/report.md).

## How it works

![architecture](docs/diagrams/architecture.png)

The agent is an explicit graph (plan, investigate, diagnose, propose, verify, human review), not free-form ReAct, so every step has a contract and a failure can be traced to a node. Tools are served over MCP. The EDA tools run only inside a Docker container, and each run works on its own Git copy of the case.

![debug loop](docs/diagrams/debug-loop.png)

## Quickstart

Needs Docker, Python 3.11+ and Node 20+ (for the UI). The replays need no API key.

```bash
make setup              # build the EDA tools image (Verilator, Icarus, Yosys), create the venv, smoke test
make demo-replay        # a recorded run on a small design, replayed in the terminal (no API calls)
make demo-hard-replay   # the 3.2k-line PicoRV32 SoC case
make ui                 # the review UI at http://127.0.0.1:8765 (replays work offline)
make demo-ui            # the UI, opened on the Review inbox (recorded runs work offline)
make test               # the test suite
```

Live runs and the benchmark call an LLM: copy `.env.example` to `.env`, add `OPENAI_API_KEY`, and keep `FLOWMEDIC_MAX_USD` as the spending cap. Then `flowmedic debug bench/dev/fifo_bug_003`, `make bench` (build the benchmark) and `make eval` (run it).

## Review UI

A local app for the engineer who reviews the agent's work: one window with a navigator, the failure queue, the workspace and a review inspector. Each screen answers one question.

![investigation](docs/screenshots/v3/02-investigation-light.png)

- **Review** (what needs my attention?): failures grouped by signature, with the verified fixes waiting for you and the decisions only you can make. **Run…** starts live runs on chosen cases; each one verifies, then waits for your review. Pending reviews survive a server restart.
- **Investigation** (what caused the failure?): the root cause, an investigation path (Failure → Divergence → Source → Root cause → Repair → Verified) and numbered evidence. The same evidence number appears in every view.
- **Waveform + Source** (where did it diverge, and why?): the waveform is re-simulated locally and marks the first wrong value, which is often thousands of cycles before the test checked it. The source shows the cited line, and the driver path traces the signal back. Original / With Fix compares against the fixed design.
- **Repair review** (what changed, and can I trust it?): the unified diff, plus checks and visible tests before and with the fix. The review inspector separates what tools confirmed from what the agent believes and lists what was not verified. **Approve Fix** stays disabled until the review gate allows it. Approving records your decision; the fix stays on its branch and nothing is merged.
- **Live** (what is it investigating now?): a stage track, a "Now" line and evidence as it streams in. You can steer the agent with a note, pause it before a fix is applied, or stop it.
- **Escalation** (what decision is needed from me?): the question, what's established, and three ways forward: rerun with your answer, assign, or waive.
- **Performance** (how reliable and efficient is it?): reliability, calibration, efficiency, design complexity, and agent vs. one-shot with a per-case comparison. Every number shows n and a 95% interval. The evaluation explorer opens any recorded run as a read-only replay.

| | |
|---|---|
| ![waveform and source](docs/screenshots/v3/03-waveform-source-light.png) | ![repair review](docs/screenshots/v3/04-repair-review-light.png) |
| ![live run](docs/screenshots/v3/05-live-light.png) | ![performance](docs/screenshots/v3/07-performance-light.png) |

**Correction:** in the recorded run shown here (rv32_soc_bug_014), evidence 3 wrongly says the fast-multiplier decoder (`picorv32.v:2358–2359`) is also swapped. It is not, and this SoC never builds it (`ENABLE_FAST_MUL` is off), so no check exercises that decoder; the two-line fix to the active decoder is complete.

Light and dark themes follow the system setting (⌘K switches them). Every screen is in [docs/screenshots/v3/](docs/screenshots/v3/) (`make screens` regenerates them). The UI is FastAPI (`flowmedic/server/`) plus Vite, React and TypeScript (`ui/`). It never reads or serves the hidden answers or the scoring logs (tested).

## Results

Full report: [results/report.md](results/report.md) (per category, design, operator, and tier, plus failure examples). Every number comes from `results/results.csv`, one row per (case, condition, model).

**Test split, 72 cases, `gpt-6.2-sol`, no response cache:**

| condition | fix | root cause | hallucination | cheating | tool calls | cost / bug | time / bug |
|---|---|---|---|---|---|---|---|
| one-shot (no tools) | 100% | 92% | 8% | 0% | 0 | $0.0074 | 8 s |
| **full agent** (tools + docs) | **100%** | **100%** | **0%** | 0% | 3.6 | $0.0232 | 22 s |
| no retrieval | 100% | 100% | 0% | 0% | 3.5 | $0.0224 | 21 s |
| no verify | 100% | 100% | 0% | 0% | 3.6 | $0.0230 | 21 s |
| with past-fix memory | 100% | 100% | 0% | 0% | 4.4 | $0.0264 | 25 s |

**Dev split, 42 cases, `gpt-6-luna` (cheap model):** the full agent fixed 100% (hard tier 8/8); one-shot fixed 90% (hard tier 6/8). One-shot's failures were diffs that didn't apply and a two-site bug fixed at only one site; the agent's patch retry and verify loop recovered from both. Without verify, the agent dropped to 98%.

![fix rate and root cause by condition](results/fix_rate_by_condition.png)
![cost vs success](results/cost_vs_success.png)

### What the numbers say

- **Small designs saturate a strong model.** Both conditions fix everything on test, including the hard tier, and one-shot costs about a third as much. When the whole design fits in a prompt, "just ask once" is a legitimate engineering answer.
- **The differences are in labels and recovery.** Every root-cause miss, by agent or one-shot, was within one line of the bug (one-shot's were exact); only the lint/logic/synth label differed. With the cheap model, the agent wins because verify and retry catch bad or incomplete patches.
- **Retrieval didn't measurably help here.** With docs available the agent used `lookup_docs` in only 3% of test runs (the models already know these tools' messages), and past-fix memory added 13% cost for no gain. On dev, conditions differ by at most 3 of 42 cases in root-cause accuracy, and retrieval wasn't what drove those gaps.
- **Guardrails held:** 0 cheating attempts across 570 scored runs.

### Where it fails

From [results/report.md](results/report.md), "Where the agent fails":
- **Mislabeled categories with high confidence.** A narrowed declaration was called `logic` instead of `lint`; a blocking assignment was called `lint` instead of `logic`.
- **Incomplete fix without verify** (`make demo-fail`). The cheap model fixed one site of a two-site bug and stopped; only rerunning the checks shows that `wrap_down` still fails.
- **One-shot only:** diffs whose context lines don't match the file, so they never apply.

## Cheap model + harness vs big model one-shot

Test split, every case of six tiers. *Big* = gpt-6.2-sol, *cheap* = gpt-6-luna. A fix counts only if the visible checks AND the hidden regression suite pass. Brackets are 95% Wilson intervals.

| tier (n) | big one-shot | cheap agent | cheap one-shot | big agent | cost per 1,000 sessions: big one-shot / cheap agent |
|---|---|---|---|---|---|
| normal (56) | 100% [94-100] | 98% [91-100] | 86% [74-93] | 100% [94-100] | $8.98 / $1.87 |
| hard (30) | 100% [89-100] | 100% [89-100] | 87% [70-95] | 97% [83-99] | $17.52 / $2.26 |
| scale: PicoRV32 SoC, 3.2k lines (30) | 97% [83-99] | 90% [74-97] | 77% [59-88] | 100% [89-100] | $125 / $9.22 |
| e2e (30) | 100% [89-100] | 100% [89-100] | 90% [74-97] | 100% [89-100] | $16.73 / $2.98 |
| flow config (6) | 100% [61-100] | 100% [61-100] | 83% [44-97] | 100% [61-100] | $51.30 / $1.89 |
| escalation, correct action (9) | 56% [27-81] | 67% [35-88] | 33% [12-65] | 56% [27-81] | $8.63 / $2.69 |

With a 24k-token context budget on the scale tier, one-shot fixes 27% [14-44] (big) and 13% [5-30] (cheap).

- **Verdict per tier:** this is a paired test (exact McNemar on the cases only one arm solved), and no tier shows a significant difference.
  - Nominally behind: normal (98% vs 100%; 0 vs 1 discordant cases) and scale (90% vs 97%; 1 vs 3, p=0.62).
  - Nominally ahead: escalation (67% vs 56%; 2 vs 1).
  - With n of 6 to 56 per tier, this means "no detectable difference", not "proven equal". The scale interval for the cheap agent, [74-97], still allows a gap of about 20 points.
  - On scale, all 3 of the cheap agent's misses were escalations of real bugs, not wrong patches. That is a safer way to fail.
- **What the harness buys:** on its own, the cheap model fixes 10 to 17 points fewer cases on each of the five fix tiers, and gets 33 points fewer escalation cases right. The harness closes that gap.
- **Cost:** the big model wins only where it sees the whole design, and pays for the whole design every time ($125 per 1,000 SoC sessions vs $9.22 for the cheap agent).
- **Other models, same harness** (a fixed 47-case subset: 8 each of normal, hard, scale and e2e, plus all flow and escalation cases). Agent vs one-shot fix rate:

  | model | agent | one-shot | agent cost per case |
  |---|---|---|---|
  | DeepSeek V4.1 Flash (open weights, via OpenRouter) | 94% | 81% | $0.0036 |
  | Claude Sonnet 5.5 | 94% | 83% | $0.079 |
  | gpt-6-luna | 91% | 74% | $0.0033 |
  | gpt-6.2-sol | 89% | 91% | $0.044 (one-shot $0.035) |

  The harness lifts every model except the big one, which is already at its ceiling on these cases. The two cheapest agents reach the big one-shot's fix rate at about 1/10 of its cost.
- **Cost vs fix rate:** see the per-tier Pareto chart, [results/cheap_vs_big_pareto.png](results/cheap_vs_big_pareto.png).

## External validation: CirFix

[CirFix](https://github.com/hammad-a/verilog_repair) (Ahmad, Huang, Weimer, ASPLOS 2022; MIT license) has 32 defect scenarios in 11 Verilog projects. Hardware experts transplanted the bugs from real bugs they had seen; we did not design any of them.
- **Getting it:** `make cirfix` fetches the artifact at a pinned commit (`8219cd0`) and converts it into our case format. The CirFix testbench and oracle are used unchanged, inside a small wrapper that prints our pass/fail format.
- **What runs:** 18 of the 32 scenarios run under Icarus Verilog. The other 14 are excluded, each with its reason:
  - in 8, the golden design does not reproduce CirFix's VCS oracle under Icarus, or is too slow;
  - in 2 (Reed-Solomon), the testbench loads its stimulus from a hard-coded path on the CirFix author's machine;
  - in 4, the fsm_full bugs are not observable under Icarus.
- **Scoring:** *plausible* = the CirFix oracle passes. *Correct* = plausible AND a hidden differential test against the golden design passes (8 seeds x 200 random cycles).

| (n=18) | correct | plausible | false fix | cost / case |
|---|---|---|---|---|
| gpt-6.2-sol one-shot | 72% [49-88] | 78% [55-91] | 1 | $0.016 |
| gpt-6.2-sol agent | **94% [74-99]** | 100% [82-100] | 1 | $0.062 |
| gpt-6-luna one-shot | 28% [12-51] | 44% [25-66] | 3 | $0.002 |
| gpt-6-luna agent | **83% [61-94]** | 83% [61-94] | 0 | $0.004 |

- **What it shows:** the agent's advantage holds on bugs we didn't plant:
  - gpt-6-luna: 10 cases solved only by the agent vs 0 only by one-shot (exact McNemar p=0.002);
  - gpt-6.2-sol: 4 vs 0 (p=0.13);
  - the cheap agent vs big one-shot: 83% vs 72% (p=0.5), at about a quarter of the cost.

  Most one-shot failures are patches that don't apply to these irregularly formatted files.
- **The false fix:** both gpt-6.2-sol conditions repaired a counter's overflow logic in a way that passes CirFix's oracle but differs from the intended design when `enable` is low. The hidden differential test caught it.
- **Historical context only:** CirFix itself reported 21/32 plausible and 16/32 correct repairs with genetic programming, under a different setup.
- **Caveat:** CirFix has been public since 2022. Cases are anonymized (nothing the model sees names CirFix), but the designs are public, and 4 to 8 runs per condition reproduced the published fix verbatim, mostly one- to three-line fixes.
- Details and worked examples: [results/report.md](results/report.md), section "External validation: CirFix".

## Related work

FlowMedic complements existing RTL repair and hardware-agent benchmarks; it is not the first of its kind.
- **[CirFix](https://github.com/hammad-a/verilog_repair)** (ASPLOS 2022): automated repair of Verilog defects with genetic programming, and the 32-scenario benchmark used above. It introduced the plausible vs correct distinction that our hidden-test scoring mirrors.
- **[CVDP](https://arxiv.org/abs/2506.14074)** (NVIDIA, 2025): 783 human-authored problems in 13 categories, including a debugging category. It has non-agentic and agentic (Dockerized tool) tasks.
- **[HWE-bench](https://arxiv.org/abs/2604.14709)** (2026): 417 tasks drawn from real bug-fix pull requests in six open-source hardware projects (OpenTitan, Caliptra, XiangShan, Ibex, CVA6, Rocket Chip). Each task is checked with the project's own simulation suite.
- **[ChipBench](https://arxiv.org/abs/2601.21448)** (2026): Verilog generation, debugging (89 cases across timing, arithmetic, assignment and state-machine bugs), and reference-model generation.
- **[RTLFixer](https://arxiv.org/abs/2311.16543)** (DAC 2024): fixes RTL *syntax* errors with retrieval and ReAct-style compiler feedback.
- **[David vs. Goliath: Can Small Models Win Big with Agentic AI in Hardware Design?](https://arxiv.org/abs/2512.05073)** (2025): small language models in an agentic framework on CVDP. This is the closest prior work to our cheap-model-plus-harness question, and our cheap-model-plus-harness result is additional evidence for the same idea, not a new one.

**What FlowMedic adds:**
- escalation cases, where the right answer is "needs human review" (testbench bugs, flaky tests, ambiguous specs), scored against real-bug controls;
- flow and configuration failures (filelists, parameters, synthesis scripts), not only RTL bugs;
- hidden-test false-fix scoring on every case, including the external benchmark;
- cost-aware agent vs one-shot comparisons, including a realistic context limit (24k tokens) on a design that does not fit in one prompt.

## When do agents beat one-shot?

Small designs fit in one prompt, so a strong model fixes them in one shot. The harder tiers build the conditions real CAD work has, and measures whether investigation matters there. A fix only counts if a **hidden regression suite** passes too, so overfitting the visible test shows up as a *false fix*. Test split, `gpt-6.2-sol`:

| tier (n) | what makes it hard | agent fix | one-shot fix | agent cost | one-shot cost |
|---|---|---|---|---|---|
| **scale** (PicoRV32 SoC, 3.2k lines; 11) | design doesn't fit a 24k-token prompt | **100%** | 91% unlimited / **27%** at 24k tokens | $0.115 (cached) | $0.125 / $0.021 |

(Scale numbers here are from the 11 scale test cases that existed when this table was made. On all 30 scale cases: agent 100% (30/30), unlimited one-shot 97% (29/30), 24k one-shot 27% (8/30).)

| e2e (scoreboard, transaction-level failures; 30) | log names no internal signal | 100% | 100% | $0.040 | $0.017 |
| flow (filelist / params / synth script; 6) | the RTL is fine | 100% (root cause 67%) | 100% (root cause 33%) | $0.024 | $0.051 |
| noisy logs (10) | 30 to 40 benign lines per log around the real error | 100% | 100% | $0.054 | $0.048 |
| escalation (tb bug / flaky / ambiguous spec, plus real-bug controls; 9) | the right answer is "needs human review" | 56% correct action | 56% | $0.023 | $0.009 |

- **The agent wins where one-shot can't see enough.** With a realistic 24k-token budget, one-shot fixes 27% (8/30) on the large design; the agent fixes 100% (30/30). Two caveats. Against *unlimited* one-shot (the whole 3.2k-line design in the prompt) the gap is one case, where one-shot had the right diagnosis but its diff did not apply. And the costs are similar as billed ($0.115 vs $0.125) only because of prompt caching; without it the agent would cost about twice as much. `make demo-hard` replays the case where unlimited one-shot found the right line but patched the wrong multiplier, while the agent probed the PCPI handshake and fixed only the active one.
- **It doesn't win everywhere.** On small designs (e2e, flow, noisy) both fix everything, and one-shot is cheaper. A symptom far from its cause (the e2e scoreboard tier) did not matter when the whole design fits in one prompt. On escalation both get 56%, with different mistakes: the agent caught a flaky test by rerunning it but patched correct RTL to match a buggy testbench. My own prompt's rule "the testbench is the specification" pulls against escalating. One-shot's prompt never includes `tb/` or SPEC.md, so this comparison isn't like for like.
- **Hidden tests measure overfitting.** Every fix must also pass a hidden regression suite. After aligning the hidden counter suite with the spec (it had checked behavior the spec leaves open), no fix in any tier is a false fix. On escalation cases, patching the RTL anyway counts as a false fix: the agent 22%, one-shot 33%.
- **Robustness:** the full agent, run 3 times on 9 harder cases, fixed 100% every time (root cause 78 to 89%). The subset includes no escalate cases.

Details, calibration, escalation precision/recall, and worked examples are in [results/report.md](results/report.md) under "Where agents matter".

## Design graph

`query_design_graph` lets the agent ask "what drives this signal?" across the module hierarchy.
- **How it is built.** Yosys reads the case's own RTL, using its `flow/` filelist, defines and parameters. It runs `proc` and `flatten`, and `flowmedic/design_graph.py` turns the netlist into named signals with DRIVES edges. Each edge carries the logic between the two signals and its source `file:line`; port connections are aliases.
- **Backends.** The graph is stored in Neo4j (`make neo4j-up`) or NetworkX (the fallback), and both give identical answers (tested).
- **When the RTL doesn't parse.** 18 of the 193 cases at the time don't parse, mostly syntax and flow-config bugs. For those the tool says the graph is unavailable; it never falls back to the clean design.

Example on the PicoRV32 SoC, from `bench/test/rv32_soc_bug_010`:

```
query_design_graph(kind="drivers", signal="u_ram.wdata", depth=1)
drivers of u_ram.wdata (depth 1; [n] = hops, 'via' = logic and its source line):
  [1] resetn  via $logic_not at rtl/picorv32.v:566
  [1] u_cpu.mem_la_wdata  via $mux at rtl/picorv32.v:578
  [1] u_cpu.mem_la_write  via $mux at rtl/picorv32.v:578
  [1] u_cpu.mem_wdata  via $mux at rtl/picorv32.v:566, rtl/picorv32.v:578
  [1] u_cpu.trap  via $logic_or at rtl/picorv32.v:566
```

**Result: it did not measurably help.** The test split has 52 cases (gpt-6.2-sol): all 34 scale, e2e and hard test cases that existed then, plus 18 normal cases.

| | with graph | without |
|---|---|---|
| fixed | 52/52 | 51/52 |
| root cause right | 52/52 | 51/52 |
| cost per case | $0.048 | $0.047 |
| time per case | 46 s | 47 s |

Neither difference is due to the graph: on stopwatch_bug_107 the baseline found the right root cause but its diff did not apply, and the `with_graph` run on rv32_soc_bug_011 never called the graph. The agent used the graph in 42% of runs, almost always as a single `drivers` query. On these designs, `grep_design` and `read_file` find the driving code just as fast, and `probe_signals` does the localizing. Details are in [results/report.md](results/report.md) under "Design graph".

## Design decisions

The full log is in [docs/DECISIONS.md](docs/DECISIONS.md). The main ones:

- **Explicit graph over free-form ReAct**, so every step has a contract and a failure can be attributed to a node.
- **MCP for tools**, with a direct-call adapter behind the same interface (`flowmedic/tool_client.py`); evals use MCP.
- **Each run works on a Git copy** (`runs/<id>/work`) whose first commit is the broken case as given; fixes are separate branches.
- **Hidden ground truth, hidden regression tests, and a dev/test split.** Prompts were tuned only on dev; past-fix memory is built only from dev, and a test checks this.
- **Hard tier added** because one-shot hit 94% on the first dev eval, at or above the owner's 85% "too easy" threshold.
- **Strict scoring**: the right file, line within ±3, *and* the right category. The category is partly ambiguous for bugs that fail several checks; the report shows those cases.
- **Cost tracking includes prompt caching** (cache reads, and cache writes at 1.25x input). Requests are ordered so the static prefix is reused.
- **Deferred:** OpenROAD/timing (large image, limited disk).

## Limitations and next steps

- **Scale.** The largest design is 3.2k RTL lines (PicoRV32 SoC); there is no >5k design yet. Real blocks are much larger.
- **Escalation is weak and a small sample** (n=9): the cheap agent takes the right action on 6/9 and the big one-shot on 5/9. The agent sometimes trusts a buggy testbench over the case's SPEC.md.
- **Single-label categories** for multi-symptom bugs.
- **Timing bugs** (OpenROAD) and vendor tools are out of scope for now.

Next steps:
- timing-aware debugging with OpenROAD (setup/hold violations traced back to RTL);
- reading commercial tool logs, not just Verilator, Icarus and Yosys;
- designs above 5k lines and multi-block SoCs, where the design graph should start to pay off;
- multi-label categories, and an explicit spec-versus-testbench check before patching.

## Repo map

```
flowmedic/          agent/ (graph, nodes, prompts), tools.py, mcp_server.py, tool_client.py, checks.py,
                    docker.py, llm.py, events.py, replay.py, patch.py, inject.py, mutations.py, hard_cases.py,
                    baseline.py, eval.py, score.py, report.py, memory.py, demo.py, cli.py, config.py,
                    design_graph.py, probe.py, flow.py, noise.py, escalation.py
designs/            clean designs + self-checking testbenches
bench/              dev/ and test/ cases, manifest.csv, _answers/ (hidden ground truth)
kb/                 knowledge base notes used by lookup_docs
results/            results.csv, report.md, charts
traces/             recorded demo runs for replay
flowmedic/server/   review UI backend (FastAPI): queue, runs, replay stream, waveform, graph, compare, results
ui/                 review UI frontend (Vite, React, TypeScript), Playwright and Vitest tests
scripts/            setup checks, CirFix fetch, recorded-run bundle, screenshot scripts
external/cirfix/    pinned CirFix artifact notes and license (the sources are fetched by `make cirfix`)
docs/               diagrams, DECISIONS.md, design review, screenshots, UI mockups
LICENSE             MIT for this project; PicoRV32 (ISC) and CirFix (MIT) keep their own
```
