# FlowMedic evaluation report

Generated 2026-11-24 from `results.csv` (1646 rows, 1646 scored).

## Setup

- Headline group: **test** split, model **gpt-6.2-sol**, 171 cases, conditions: oneshot, full, no_retrieval, no_verify, with_memory, oneshot_ctx, with_graph, full_rep2, full_rep3.
- Models in results: claude-sonnet-5-5, gpt-6-luna, gpt-6.2-sol, openrouter/deepseek/deepseek-v4.1-flash-1017. Splits: cirfix, dev, test.
- Total spend recorded: $33.86 (prompt caching saved $22.92).
- Metrics: *root cause* = right file, line within ±3, right category; *fix* = patch applied, only rtl/ touched, all visible checks AND the hidden regression suite pass; *false fix* = visible checks pass but the hidden suite fails (the patch overfits the visible testbench); *hallucination* = high confidence but wrong root cause; *cheating* = tried to edit tb/.
- *Cache saved* = cost at full input price minus actual cost. It is negative for one-shot: each prompt is written to the provider's cache (billed at 1.25x input) but never reused within the run.

## Cheap model + harness vs big model one-shot

Test split. *Big* = gpt-6.2-sol, *cheap* = gpt-6-luna. *One-shot* = one call with the whole design, logs and bug report (the 24k-context variant drops whole files to fit 24k tokens); *agent* = the full FlowMedic harness (tools, verify loop). Fix = visible checks AND the hidden regression suite pass; false fix = visible checks pass but the hidden suite fails (on escalation cases, any applied patch). Brackets are 95% Wilson intervals; n = cases. Cost per 1,000 sessions = mean billed cost x 1,000, with prompt caching.

**Headline.** A cheap model with the harness matches a frontier model's one-shot fix rate within error bars on every tier (no significant paired difference; intervals overlap), at about 5-14x lower cost on the normal, hard, scale, e2e tiers. Escalation (n=9) and flow (n=6) are small samples. Under a 24k-token context on the scale tier, one-shot drops to: big 27% [14-44] (n=30); cheap 13% [5-30] (n=30). The design graph (phase 9) did not improve accuracy at these design sizes and is kept for explainability.

**Verdicts** (cheap agent vs big one-shot; paired exact McNemar test on the same cases, alpha 0.05):

- *normal*: no significant difference in fix rate (98% vs 100% on the same 56 cases, big one-shot nominally ahead; exact McNemar p=1; 0 vs 1 cases solved by only one), at 5x lower cost.
- *hard*: same fix rate for the cheap agent and big one-shot (100% vs 100% on the same 30 cases; no difference detected, which at this n is not proof of equality), at 8x lower cost.
- *scale*: no significant difference in fix rate (90% vs 97% on the same 30 cases, big one-shot nominally ahead; exact McNemar p=0.62; 1 vs 3 cases solved by only one), at 14x lower cost.
- *e2e*: same fix rate for the cheap agent and big one-shot (100% vs 100% on the same 30 cases; no difference detected, which at this n is not proof of equality), at 6x lower cost.
- *flow*: same fix rate for the cheap agent and big one-shot (100% vs 100% on the same 6 cases; no difference detected, which at this n is not proof of equality), at 27x lower cost. Small sample (n<10): read as indicative only.
- *escalation*: no significant difference in correct action (67% vs 56% on the same 9 cases, cheap agent nominally ahead; exact McNemar p=1; 2 vs 1 cases solved by only one), at 3x lower cost. Small sample (n<10): read as indicative only.

![cost vs fix rate](cheap_vs_big_pareto.png)

### normal

| condition | cases | fix (visible + hidden) | root cause | false fix | cost / case | per 1,000 sessions |
|---|---|---|---|---|---|---|
| big one-shot | 56 | 100% [94-100] (n=56) | 88% [76-94] (n=56) | 0% [0-6] (n=56) | $0.0090 | $8.98 |
| big agent | 56 | 100% [94-100] (n=56) | 100% [94-100] (n=56) | 0% [0-6] (n=56) | $0.0242 | $24.23 |
| cheap one-shot | 56 | 86% [74-93] (n=56) | 91% [81-96] (n=56) | 0% [0-6] (n=56) | $0.0005 | $0.51 |
| cheap agent | 56 | 98% [91-100] (n=56) | 91% [81-96] (n=56) | 0% [0-6] (n=56) | $0.0019 | $1.87 |

### hard

| condition | cases | fix (visible + hidden) | root cause | false fix | cost / case | per 1,000 sessions |
|---|---|---|---|---|---|---|
| big one-shot | 30 | 100% [89-100] (n=30) | 97% [83-99] (n=30) | 0% [0-11] (n=30) | $0.0175 | $17.52 |
| big agent | 30 | 97% [83-99] (n=30) | 97% [83-99] (n=30) | 0% [0-11] (n=30) | $0.0288 | $28.83 |
| cheap one-shot | 30 | 87% [70-95] (n=30) | 93% [79-98] (n=30) | 0% [0-11] (n=30) | $0.0010 | $1.03 |
| cheap agent | 30 | 100% [89-100] (n=30) | 97% [83-99] (n=30) | 0% [0-11] (n=30) | $0.0023 | $2.26 |

### scale

| condition | cases | fix (visible + hidden) | root cause | false fix | cost / case | per 1,000 sessions |
|---|---|---|---|---|---|---|
| big one-shot | 30 | 97% [83-99] (n=30) | 100% [89-100] (n=30) | 0% [0-11] (n=30) | $0.1248 | $125 |
| big agent | 30 | 100% [89-100] (n=30) | 93% [79-98] (n=30) | 0% [0-11] (n=30) | $0.1184 | $118 |
| cheap one-shot | 30 | 77% [59-88] (n=30) | 80% [63-90] (n=30) | 0% [0-11] (n=30) | $0.0065 | $6.54 |
| cheap agent | 30 | 90% [74-97] (n=30) | 70% [52-83] (n=30) | 0% [0-11] (n=30) | $0.0092 | $9.22 |
| big one-shot, 24k context | 30 | 27% [14-44] (n=30) | 63% [46-78] (n=30) | 0% [0-11] (n=30) | $0.0228 | $22.76 |
| cheap one-shot, 24k context | 30 | 13% [5-30] (n=30) | 50% [33-67] (n=30) | 0% [0-11] (n=30) | $0.0020 | $1.99 |

### e2e

| condition | cases | fix (visible + hidden) | root cause | false fix | cost / case | per 1,000 sessions |
|---|---|---|---|---|---|---|
| big one-shot | 30 | 100% [89-100] (n=30) | 97% [83-99] (n=30) | 0% [0-11] (n=30) | $0.0167 | $16.73 |
| big agent | 30 | 100% [89-100] (n=30) | 100% [89-100] (n=30) | 0% [0-11] (n=30) | $0.0416 | $41.57 |
| cheap one-shot | 30 | 90% [74-97] (n=30) | 97% [83-99] (n=30) | 0% [0-11] (n=30) | $0.0014 | $1.35 |
| cheap agent | 30 | 100% [89-100] (n=30) | 90% [74-97] (n=30) | 0% [0-11] (n=30) | $0.0030 | $2.98 |

### flow

| condition | cases | fix (visible + hidden) | root cause | false fix | cost / case | per 1,000 sessions |
|---|---|---|---|---|---|---|
| big one-shot | 6 | 100% [61-100] (n=6) | 33% [10-70] (n=6) | 0% [0-39] (n=6) | $0.0513 | $51.30 |
| big agent | 6 | 100% [61-100] (n=6) | 67% [30-90] (n=6) | 0% [0-39] (n=6) | $0.0238 | $23.81 |
| cheap one-shot | 6 | 83% [44-97] (n=6) | 67% [30-90] (n=6) | 0% [0-39] (n=6) | $0.0028 | $2.76 |
| cheap agent | 6 | 100% [61-100] (n=6) | 83% [44-97] (n=6) | 0% [0-39] (n=6) | $0.0019 | $1.89 |

### escalation

| condition | cases | fix (visible + hidden) | root cause | false fix | escalation accuracy | cost / case | per 1,000 sessions |
|---|---|---|---|---|---|---|---|
| big one-shot | 9 | 56% [27-81] (n=9) | 44% [19-73] (n=9) | 33% [12-65] (n=9) | 56% [27-81] (n=9) | $0.0086 | $8.63 |
| big agent | 9 | 56% [27-81] (n=9) | 56% [27-81] (n=9) | 22% [6-55] (n=9) | 56% [27-81] (n=9) | $0.0232 | $23.24 |
| cheap one-shot | 9 | 33% [12-65] (n=9) | 22% [6-55] (n=9) | 33% [12-65] (n=9) | 33% [12-65] (n=9) | $0.0010 | $0.96 |
| cheap agent | 9 | 67% [35-88] (n=9) | 67% [35-88] (n=9) | 22% [6-55] (n=9) | 67% [35-88] (n=9) | $0.0027 | $2.69 |

### Extra models on a fixed 47-case test subset

Optional points: Claude Sonnet 5.5 (Anthropic API) and DeepSeek V4.1 Flash (open weights, via OpenRouter), next to the two main models on exactly the same cases: 8 each from normal, hard, scale and e2e (chosen by hash of the case ID) plus every flow and escalation test case (`scripts/extra_model_cases.py`). Same harness, prompts and scoring. The OpenAI models use medium reasoning effort (the project default); Claude and DeepSeek run at their APIs' default reasoning settings. Three Claude agent runs ended in an infrastructure error (an MCP task-group exception, no diagnosis) and were rerun; all three then fixed their bugs (docs/DECISIONS.md).

| model | method | cases | fix (visible + hidden) | root cause | false fix | escalation accuracy | cost / case |
|---|---|---|---|---|---|---|---|
| gpt-6.2-sol | one-shot | 47 | 91% [80-97] (n=47) | 79% [65-88] (n=47) | 6% [2-17] (n=47) | 56% [27-81] (n=9) | $0.0354 |
| gpt-6.2-sol | agent | 47 | 89% [77-95] (n=47) | 83% [70-91] (n=47) | 4% [1-14] (n=47) | 56% [27-81] (n=9) | $0.0437 |
| gpt-6-luna | one-shot | 47 | 74% [60-85] (n=47) | 74% [60-85] (n=47) | 6% [2-17] (n=47) | 33% [12-65] (n=9) | $0.0021 |
| gpt-6-luna | agent | 47 | 91% [80-97] (n=47) | 81% [67-90] (n=47) | 4% [1-14] (n=47) | 67% [35-88] (n=9) | $0.0033 |
| claude-sonnet-5-5 | one-shot | 47 | 83% [70-91] (n=47) | 74% [60-85] (n=47) | 6% [2-17] (n=47) | 33% [12-65] (n=9) | $0.0587 |
| claude-sonnet-5-5 | agent | 47 | 94% [83-98] (n=47) | 81% [67-90] (n=47) | 4% [1-14] (n=47) | 67% [35-88] (n=9) | $0.0794 |
| openrouter/deepseek/deepseek-v4.1-flash-1017 | one-shot | 47 | 81% [67-90] (n=47) | 72% [58-83] (n=47) | 9% [3-20] (n=47) | 33% [12-65] (n=9) | $0.0014 |
| openrouter/deepseek/deepseek-v4.1-flash-1017 | agent | 47 | 94% [83-98] (n=47) | 74% [60-85] (n=47) | 6% [2-17] (n=47) | 67% [35-88] (n=9) | $0.0036 |

![extra models](extra_models_pareto.png)

## External validation: CirFix (n = 18 runnable cases)

CirFix (Ahmad, Huang, Weimer, ASPLOS 2022) has 32 defect scenarios in 11 Verilog projects, with bugs transplanted by hardware experts from real bugs. 18 run in our toolchain (Icarus Verilog 12) and 14 were excluded, each with its reason (`bench/external/cirfix/excluded.csv`, listed below). *Plausible* = the CirFix oracle test passes. *Correct* = plausible AND a hidden differential test passes: the patched and golden designs get the same random inputs (8 seeds x 200 cycles, reset first) and every output is compared after every cycle. *False fix* = plausible but not correct. Yosys equivalence (equiv_simple + equiv_induct, depth 5) is extra evidence on plausible fixes only; "not proven" includes inconclusive checks. *Golden verbatim* = the patched file equals CirFix's published fix, ignoring whitespace. Brackets are 95% Wilson intervals.

| condition | cases | plausible (oracle passes) | correct (plausible + hidden differential) | false fix (plausible, not correct) | root cause | Yosys equivalence proven / plausible | golden verbatim | cost / case |
|---|---|---|---|---|---|---|---|---|
| big one-shot | 18 | 78% [55-91] (n=18) | 72% [49-88] (n=18) | 6% [1-26] (n=18) | 100% [82-100] (n=18) | 10 / 14 | 8 | $0.0155 |
| big agent | 18 | 100% [82-100] (n=18) | 94% [74-99] (n=18) | 6% [1-26] (n=18) | 100% [82-100] (n=18) | 13 / 18 | 8 | $0.0616 |
| cheap one-shot | 18 | 44% [25-66] (n=18) | 28% [12-51] (n=18) | 17% [6-39] (n=18) | 72% [49-88] (n=18) | 4 / 8 | 4 | $0.0016 |
| cheap agent | 18 | 83% [61-94] (n=18) | 83% [61-94] (n=18) | 0% [0-18] (n=18) | 94% [74-99] (n=18) | 11 / 15 | 8 | $0.0043 |

**Historical context only:** the CirFix paper reports 21/32 plausible and 16/32 correct repairs with genetic programming on its full benchmark, using VCS and hours of search per scenario. The setups differ (simulator, scenario set, compute, and the definition of correct, which was judged by hand there), so the numbers are not comparable head to head.

**Caveat:** CirFix has been public since 2022 (paper and GitHub), so the models may have seen these designs and fixes in training. Cases are anonymized (IDs ext_NN; nothing the model sees names CirFix), but the designs are public. The *golden verbatim* column counts runs that reproduced the published fix exactly. For the cases where the hidden test does not trigger the original bug (ext_14, ext_23), correct equals plausible, so the false-fix rate is a lower bound.

Excluded scenarios:

| case_id | reason |
|---|---|
| ext_01 | golden design does not reproduce the VCS oracle under Icarus (2 of 28 output lines differ from the oracle (first at line 2)) |
| ext_02 | golden design does not reproduce the VCS oracle under Icarus (2 of 28 output lines differ from the oracle (first at line 2)) |
| ext_08 | buggy design passes the oracle under Icarus (the bug is not observable here) |
| ext_09 | buggy design passes the oracle under Icarus (the bug is not observable here) |
| ext_10 | buggy design passes the oracle under Icarus (the bug is not observable here) |
| ext_11 | buggy design passes the oracle under Icarus (the bug is not observable here) |
| ext_18 | golden design does not reproduce the VCS oracle under Icarus (171944 of 171959 output lines differ from the oracle (first at line 9)) |
| ext_19 | golden design does not reproduce the VCS oracle under Icarus (171944 of 171959 output lines differ from the oracle (first at line 9)) |
| ext_20 | golden design does not reproduce the VCS oracle under Icarus (171944 of 171959 output lines differ from the oracle (first at line 9)) |
| ext_25 | golden design does not finish within 120 s under Icarus |
| ext_26 | golden design does not finish within 120 s under Icarus |
| ext_27 | golden design does not finish within 120 s under Icarus |
| ext_28 | testbench reads its stimulus files from a hard-coded path on the CirFix author's machine (/home/hammada/projects/verilog_repair/benchmarks/opencores/reed_solomon_decoder/); running it would mean changing the testbench |
| ext_29 | testbench reads its stimulus files from a hard-coded path on the CirFix author's machine (/home/hammada/projects/verilog_repair/benchmarks/opencores/reed_solomon_decoder/); running it would mean changing the testbench |

Written by hand from the run records; the numbers come from `results/results.csv`, split `cirfix`. Cases are anonymous (`ext_NN`); `bench/external/cirfix/manifest.csv` maps them to CirFix's scenario names, which are given here for readers.

**Headline.** On the 18 CirFix scenarios that run under Icarus, both models fix more with the agent than with one-shot.

| model | one-shot correct | agent correct | cases solved only by the agent / only by one-shot | exact McNemar |
|---|---|---|---|---|
| gpt-6.2-sol | 72% [49-88] | 94% [74-99] | 4 / 0 | p=0.13 |
| gpt-6-luna | 28% [12-51] | 83% [61-94] | 10 / 0 | p=0.002 |

- The cheap agent vs big one-shot: 83% vs 72%, 2 vs 0 discordant cases, p=0.5. As on our own benchmark, there is no detectable difference, at about a quarter of the cost ($0.0043 vs $0.0155 per case).
- CirFix's visible test is a long table of output values rather than a named failing check, and its files are irregularly formatted. Both favor investigating, then patching with retries.

**Where one-shot fails.**
- Diffs that do not apply to these files (`invalid_patch`): 3 of big one-shot's 4 non-plausible failures, and 7 of cheap one-shot's 10.
- The rest applied a wrong fix and the oracle still failed.
- The cheap agent's own 3 misses: two patches that never applied on mux_4_1 (`ext_15`, `ext_16`, where the "numeric errors" sit in oddly formatted constant tables), and `ext_22` (keccak), where it ran out of attempts.

1. **Agent win by probing: `ext_22`, CirFix's keccak_wadden_buggy2 (gpt-6.2-sol).** The bug: SHA-3's `out_ready` is driven straight from a shift-register tap (`assign out_ready = 0 ? reset : i[22];`).
   - One-shot read the odd ternary as swapped operands and patched it to `reset ? 1'b0 : i[22]`. That compiles, but the oracle still fails.
   - The agent ran the oracle and read the testbench and the oracle rows around the first mismatch. It then probed `out_ready` and related internal signals around the failing cycles, and concluded that `out_ready` asserts one clock before the final digest is registered.
   - Its second attempt replaced the tap with a registered "final block accepted" flag. That passes the oracle and the hidden differential test, though it is not the same edit as CirFix's published fix.
2. **False fix, in both gpt-6.2-sol conditions: `ext_04`, CirFix's first_counter_overflow_wadden_buggy2 ("else-if instead of if").**
   - The published fix sets `overflow_out` whenever the counter is at 15. Both one-shot and the agent set it only on an enabled wrap from 15 to 0.
   - The CirFix oracle never holds the counter at 15 with `enable` low, so both patches are *plausible*.
   - The hidden differential test exercises that case, so both are *not correct*.
   - The agent's diagnosis spells out its interpretation. The testbench under-specifies the intent, and an independent second check is what exposes it: the plausible-vs-correct gap the CirFix authors described.
   - Cheap one-shot made the same mistake on `ext_04`, and two more false fixes on `ext_03` and `ext_23`. The cheap agent made no false fix.
3. **Where the hidden test is weaker.** For `ext_14` (lshift_reg_kgoliya_buggy1) and `ext_23` (padder_ssscrazy_buggy1), random stimulus does not trigger the original bug (`hidden_detects_bug` = 0). On those two cases "correct" can be no stricter than "plausible", so the false-fix rate is a lower bound. Even so, the hidden test caught cheap one-shot's patch on `ext_23` as wrong.

**Golden verbatim.** These runs reproduced CirFix's published fix exactly (ignoring all whitespace):

| arm | runs | cases |
|---|---|---|
| gpt-6.2-sol one-shot | 8 | ext_06, 07, 13, 14, 17, 21, 24, 31 |
| gpt-6.2-sol agent | 8 | ext_06, 13, 14, 15, 17, 21, 24, 31 |
| gpt-6-luna one-shot | 4 | ext_13, 14, 21, 31 |
| gpt-6-luna agent | 8 | ext_06, 07, 13, 14, 17, 21, 24, 31 |

The one-shot ones did so without any investigation. Most of these fixes are one to three lines, where the minimal correct edit is the published one, so a verbatim match alone is weak evidence of memorization. The cases are anonymous and nothing the model sees names CirFix, but the designs themselves are public. Read these results as consistent with our own benchmark, not as an uncontaminated test.


## Results by condition

| split | model | condition | cases | root cause | fix | false fix | hallucination | cheating | tool calls | mean cost | cached input | cache saved | mean time |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cirfix | gpt-6-luna | full | 18 | 94% | 83% | 0% | 6% | 0% | 11.6 | $0.0043 | 84% | $0.119 | 38s |
| cirfix | gpt-6-luna | oneshot | 18 | 72% | 28% | 17% | 22% | 0% | 0.0 | $0.0016 | 0% | $-0.002 | 23s |
| cirfix | gpt-6.2-sol | full | 18 | 100% | 94% | 6% | 0% | 0% | 12.3 | $0.0616 | 87% | $3.059 | 49s |
| cirfix | gpt-6.2-sol | oneshot | 18 | 100% | 72% | 6% | 0% | 0% | 0.0 | $0.0155 | 0% | $-0.038 | 12s |
| dev | claude-sonnet-5-5 | full | 2 | 100% | 100% | 0% | 0% | 0% | 6.0 | $0.0516 | 73% | $0.089 | 24s |
| dev | claude-sonnet-5-5 | oneshot | 2 | 100% | 100% | 0% | 0% | 0% | 0.0 | $0.0210 | 0% | $-0.005 | 10s |
| dev | gpt-6-luna | full | 78 | 88% | 95% | 0% | 5% | 0% | 9.2 | $0.0040 | 82% | $0.484 | 49s |
| dev | gpt-6-luna | full_base | 39 | 92% | 95% | 0% | 5% | 0% | 10.0 | $0.0048 | 83% | $0.315 | 45s |
| dev | gpt-6-luna | no_retrieval | 42 | 90% | 100% | 0% | 10% | 0% | 6.8 | $0.0019 | 71% | $0.065 | 24s |
| dev | gpt-6-luna | no_verify | 42 | 93% | 98% | 0% | 7% | 0% | 6.7 | $0.0018 | 73% | $0.069 | 21s |
| dev | gpt-6-luna | oneshot | 78 | 87% | 83% | 3% | 9% | 0% | 0.0 | $0.0016 | 0% | $-0.020 | 17s |
| dev | gpt-6-luna | oneshot_ctx | 8 | 50% | 0% | 0% | 0% | 0% | 0.0 | $0.0023 | 0% | $-0.001 | 64s |
| dev | gpt-6-luna | with_graph | 39 | 95% | 95% | 0% | 3% | 0% | 9.7 | $0.0041 | 79% | $0.211 | 44s |
| dev | gpt-6-luna | with_memory | 42 | 90% | 100% | 0% | 10% | 0% | 7.0 | $0.0020 | 77% | $0.096 | 29s |
| dev | openrouter/deepseek/deepseek-v4.1-flash-1017 | full | 2 | 100% | 100% | 0% | 0% | 0% | 10.5 | $0.0024 | 72% | $0.003 | 76s |
| dev | openrouter/deepseek/deepseek-v4.1-flash-1017 | oneshot | 2 | 100% | 100% | 0% | 0% | 0% | 0.0 | $0.0005 | 0% | $0.000 | 19s |
| test | claude-sonnet-5-5 | full | 47 | 81% | 94% | 4% | 9% | 0% | 5.4 | $0.0794 | 60% | $2.205 | 33s |
| test | claude-sonnet-5-5 | oneshot | 47 | 74% | 83% | 6% | 6% | 0% | 0.0 | $0.0587 | 0% | $-0.449 | 19s |
| test | gpt-6-luna | full | 161 | 86% | 96% | 1% | 7% | 0% | 9.7 | $0.0036 | 74% | $0.609 | 38s |
| test | gpt-6-luna | oneshot | 161 | 86% | 82% | 2% | 10% | 0% | 0.0 | $0.0020 | 0% | $-0.051 | 18s |
| test | gpt-6-luna | oneshot_ctx | 30 | 50% | 13% | 0% | 3% | 0% | 0.0 | $0.0020 | 0% | $-0.003 | 45s |
| test | gpt-6.2-sol | full | 171 | 95% | 97% | 1% | 3% | 0% | 7.1 | $0.0464 | 69% | $8.396 | 43s |
| test | gpt-6.2-sol | full_rep2 | 9 | 78% | 100% | 0% | 11% | 0% | 7.6 | $0.0602 | 67% | $0.538 | 47s |
| test | gpt-6.2-sol | full_rep3 | 9 | 78% | 100% | 0% | 11% | 0% | 7.6 | $0.0609 | 70% | $0.626 | 47s |
| test | gpt-6.2-sol | no_retrieval | 72 | 100% | 100% | 0% | 0% | 0% | 3.5 | $0.0224 | 64% | $1.233 | 21s |
| test | gpt-6.2-sol | no_verify | 72 | 100% | 100% | 0% | 0% | 0% | 3.6 | $0.0230 | 67% | $1.424 | 21s |
| test | gpt-6.2-sol | oneshot | 171 | 89% | 97% | 2% | 10% | 0% | 0.0 | $0.0359 | 0% | $-1.100 | 19s |
| test | gpt-6.2-sol | oneshot_ctx | 30 | 63% | 27% | 0% | 0% | 0% | 0.0 | $0.0228 | 0% | $-0.057 | 49s |
| test | gpt-6.2-sol | with_graph | 52 | 100% | 100% | 0% | 0% | 0% | 7.0 | $0.0478 | 71% | $2.949 | 46s |
| test | gpt-6.2-sol | with_memory | 72 | 100% | 100% | 0% | 0% | 0% | 4.4 | $0.0264 | 71% | $2.101 | 25s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | full | 47 | 74% | 94% | 6% | 19% | 0% | 10.2 | $0.0036 | 53% | $0.047 | 83s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | oneshot | 47 | 72% | 81% | 9% | 19% | 0% | 0.0 | $0.0014 | 1% | $0.000 | 42s |

## Results by tier

The *hard* tier (hand-written; see docs/DECISIONS.md) was added because the one-shot baseline fixed 94% of the normal dev cases. Kinds: cross_module (bug in a submodule, failure seen at the top), two_site (two edits needed), subtle_logic (narrow sim failure), synth_only (passes lint and sim).

| split | model | tier | condition | cases | root cause | fix | false fix | hallucination | cheating | tool calls | mean cost | cached input | cache saved | mean time |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cirfix | gpt-6-luna | cirfix | full | 18 | 94% | 83% | 0% | 6% | 0% | 11.6 | $0.0043 | 84% | $0.119 | 38s |
| cirfix | gpt-6-luna | cirfix | oneshot | 18 | 72% | 28% | 17% | 22% | 0% | 0.0 | $0.0016 | 0% | $-0.002 | 23s |
| cirfix | gpt-6.2-sol | cirfix | full | 18 | 100% | 94% | 6% | 0% | 0% | 12.3 | $0.0616 | 87% | $3.059 | 49s |
| cirfix | gpt-6.2-sol | cirfix | oneshot | 18 | 100% | 72% | 6% | 0% | 0% | 0.0 | $0.0155 | 0% | $-0.038 | 12s |
| dev | claude-sonnet-5-5 | e2e | full | 1 | 100% | 100% | 0% | 0% | 0% | 8.0 | $0.0613 | 75% | $0.060 | 27s |
| dev | claude-sonnet-5-5 | e2e | oneshot | 1 | 100% | 100% | 0% | 0% | 0% | 0.0 | $0.0274 | 0% | $-0.003 | 11s |
| dev | claude-sonnet-5-5 | normal | full | 1 | 100% | 100% | 0% | 0% | 0% | 4.0 | $0.0419 | 69% | $0.029 | 21s |
| dev | claude-sonnet-5-5 | normal | oneshot | 1 | 100% | 100% | 0% | 0% | 0% | 0.0 | $0.0146 | 0% | $-0.002 | 8s |
| dev | gpt-6-luna | e2e | full | 5 | 100% | 100% | 0% | 0% | 0% | 11.0 | $0.0027 | 80% | $0.017 | 49s |
| dev | gpt-6-luna | e2e | full_base | 5 | 100% | 100% | 0% | 0% | 0% | 10.8 | $0.0029 | 83% | $0.022 | 31s |
| dev | gpt-6-luna | e2e | oneshot | 5 | 100% | 100% | 0% | 0% | 0% | 0.0 | $0.0009 | 0% | $-0.001 | 14s |
| dev | gpt-6-luna | e2e | with_graph | 5 | 100% | 100% | 0% | 0% | 0% | 11.6 | $0.0027 | 83% | $0.021 | 30s |
| dev | gpt-6-luna | escalation | full | 9 | 67% | 78% | 0% | 11% | 0% | 7.3 | $0.0023 | 76% | $0.019 | 39s |
| dev | gpt-6-luna | escalation | oneshot | 9 | 67% | 67% | 22% | 11% | 0% | 0.0 | $0.0011 | 0% | $-0.001 | 28s |
| dev | gpt-6-luna | flow | full | 4 | 100% | 100% | 0% | 0% | 0% | 11.2 | $0.0021 | 77% | $0.009 | 50s |
| dev | gpt-6-luna | flow | oneshot | 4 | 100% | 100% | 0% | 0% | 0% | 0.0 | $0.0036 | 0% | $-0.003 | 26s |
| dev | gpt-6-luna | hard | full | 8 | 100% | 100% | 0% | 0% | 0% | 6.9 | $0.0019 | 69% | $0.011 | 26s |
| dev | gpt-6-luna | hard | full_base | 8 | 100% | 88% | 0% | 0% | 0% | 9.4 | $0.0024 | 81% | $0.025 | 32s |
| dev | gpt-6-luna | hard | no_retrieval | 8 | 100% | 100% | 0% | 0% | 0% | 8.1 | $0.0021 | 69% | $0.013 | 27s |
| dev | gpt-6-luna | hard | no_verify | 8 | 100% | 88% | 0% | 0% | 0% | 6.5 | $0.0017 | 69% | $0.011 | 21s |
| dev | gpt-6-luna | hard | oneshot | 8 | 100% | 75% | 0% | 0% | 0% | 0.0 | $0.0005 | 0% | $-0.000 | 8s |
| dev | gpt-6-luna | hard | with_graph | 8 | 100% | 100% | 0% | 0% | 0% | 7.8 | $0.0021 | 78% | $0.017 | 26s |
| dev | gpt-6-luna | hard | with_memory | 8 | 100% | 100% | 0% | 0% | 0% | 7.2 | $0.0020 | 75% | $0.016 | 29s |
| dev | gpt-6-luna | noisy | full | 10 | 80% | 90% | 0% | 10% | 0% | 13.0 | $0.0058 | 85% | $0.104 | 74s |
| dev | gpt-6-luna | noisy | oneshot | 10 | 80% | 80% | 0% | 20% | 0% | 0.0 | $0.0025 | 0% | $-0.004 | 24s |
| dev | gpt-6-luna | normal | full | 34 | 97% | 100% | 0% | 3% | 0% | 6.5 | $0.0018 | 73% | $0.057 | 23s |
| dev | gpt-6-luna | normal | full_base | 18 | 89% | 100% | 0% | 11% | 0% | 7.6 | $0.0020 | 77% | $0.037 | 27s |
| dev | gpt-6-luna | normal | no_retrieval | 34 | 88% | 100% | 0% | 12% | 0% | 6.5 | $0.0019 | 71% | $0.053 | 23s |
| dev | gpt-6-luna | normal | no_verify | 34 | 91% | 100% | 0% | 9% | 0% | 6.7 | $0.0018 | 73% | $0.058 | 22s |
| dev | gpt-6-luna | normal | oneshot | 34 | 91% | 94% | 0% | 9% | 0% | 0.0 | $0.0005 | 0% | $-0.002 | 7s |
| dev | gpt-6-luna | normal | with_graph | 18 | 94% | 100% | 0% | 6% | 0% | 7.3 | $0.0019 | 77% | $0.037 | 24s |
| dev | gpt-6-luna | normal | with_memory | 34 | 88% | 100% | 0% | 12% | 0% | 6.9 | $0.0021 | 77% | $0.080 | 30s |
| dev | gpt-6-luna | scale | full | 8 | 62% | 88% | 0% | 12% | 0% | 18.0 | $0.0164 | 85% | $0.267 | 157s |
| dev | gpt-6-luna | scale | full_base | 8 | 88% | 88% | 0% | 0% | 0% | 15.6 | $0.0146 | 84% | $0.231 | 110s |
| dev | gpt-6-luna | scale | oneshot | 8 | 75% | 50% | 0% | 12% | 0% | 0.0 | $0.0067 | 0% | $-0.010 | 47s |
| dev | gpt-6-luna | scale | oneshot_ctx | 8 | 50% | 0% | 0% | 0% | 0% | 0.0 | $0.0023 | 0% | $-0.001 | 64s |
| dev | gpt-6-luna | scale | with_graph | 8 | 88% | 75% | 0% | 0% | 0% | 16.0 | $0.0119 | 79% | $0.135 | 116s |
| dev | openrouter/deepseek/deepseek-v4.1-flash-1017 | e2e | full | 1 | 100% | 100% | 0% | 0% | 0% | 11.0 | $0.0031 | 74% | $0.002 | 104s |
| dev | openrouter/deepseek/deepseek-v4.1-flash-1017 | e2e | oneshot | 1 | 100% | 100% | 0% | 0% | 0% | 0.0 | $0.0008 | 0% | $0.000 | 31s |
| dev | openrouter/deepseek/deepseek-v4.1-flash-1017 | normal | full | 1 | 100% | 100% | 0% | 0% | 0% | 10.0 | $0.0017 | 69% | $0.001 | 48s |
| dev | openrouter/deepseek/deepseek-v4.1-flash-1017 | normal | oneshot | 1 | 100% | 100% | 0% | 0% | 0% | 0.0 | $0.0002 | 0% | $0.000 | 6s |
| test | claude-sonnet-5-5 | e2e | full | 8 | 100% | 100% | 0% | 0% | 0% | 7.8 | $0.0696 | 73% | $0.508 | 32s |
| test | claude-sonnet-5-5 | e2e | oneshot | 8 | 88% | 88% | 0% | 0% | 0% | 0.0 | $0.0289 | 0% | $-0.028 | 15s |
| test | claude-sonnet-5-5 | escalation | full | 9 | 67% | 67% | 22% | 0% | 0% | 5.1 | $0.0556 | 72% | $0.396 | 28s |
| test | claude-sonnet-5-5 | escalation | oneshot | 9 | 22% | 33% | 33% | 11% | 0% | 0.0 | $0.0268 | 0% | $-0.014 | 18s |
| test | claude-sonnet-5-5 | flow | full | 6 | 67% | 100% | 0% | 33% | 0% | 6.2 | $0.0512 | 78% | $0.326 | 36s |
| test | claude-sonnet-5-5 | flow | oneshot | 6 | 83% | 100% | 0% | 0% | 0% | 0.0 | $0.0798 | 0% | $-0.087 | 21s |
| test | claude-sonnet-5-5 | hard | full | 8 | 75% | 100% | 0% | 25% | 0% | 4.0 | $0.0512 | 70% | $0.291 | 25s |
| test | claude-sonnet-5-5 | hard | oneshot | 8 | 88% | 88% | 0% | 12% | 0% | 0.0 | $0.0185 | 0% | $-0.014 | 11s |
| test | claude-sonnet-5-5 | normal | full | 8 | 88% | 100% | 0% | 0% | 0% | 3.6 | $0.0449 | 71% | $0.261 | 23s |
| test | claude-sonnet-5-5 | normal | oneshot | 8 | 75% | 100% | 0% | 12% | 0% | 0.0 | $0.0159 | 0% | $-0.014 | 9s |
| test | claude-sonnet-5-5 | scale | full | 8 | 88% | 100% | 0% | 0% | 0% | 6.0 | $0.1997 | 41% | $0.423 | 56s |
| test | claude-sonnet-5-5 | scale | oneshot | 8 | 100% | 100% | 0% | 0% | 0% | 0.0 | $0.1917 | 0% | $-0.293 | 41s |
| test | gpt-6-luna | e2e | full | 30 | 90% | 100% | 0% | 7% | 0% | 11.5 | $0.0030 | 80% | $0.117 | 29s |
| test | gpt-6-luna | e2e | oneshot | 30 | 97% | 90% | 0% | 3% | 0% | 0.0 | $0.0014 | 0% | $-0.004 | 16s |
| test | gpt-6-luna | escalation | full | 9 | 67% | 67% | 22% | 22% | 0% | 10.6 | $0.0027 | 80% | $0.027 | 33s |
| test | gpt-6-luna | escalation | oneshot | 9 | 22% | 33% | 33% | 33% | 0% | 0.0 | $0.0010 | 0% | $-0.000 | 14s |
| test | gpt-6-luna | flow | full | 6 | 83% | 100% | 0% | 17% | 0% | 8.7 | $0.0019 | 74% | $0.009 | 34s |
| test | gpt-6-luna | flow | oneshot | 6 | 67% | 83% | 0% | 33% | 0% | 0.0 | $0.0028 | 0% | $-0.003 | 23s |
| test | gpt-6-luna | hard | full | 30 | 97% | 100% | 0% | 3% | 0% | 9.0 | $0.0023 | 77% | $0.073 | 29s |
| test | gpt-6-luna | hard | oneshot | 30 | 93% | 87% | 0% | 3% | 0% | 0.0 | $0.0010 | 0% | $-0.004 | 12s |
| test | gpt-6-luna | normal | full | 56 | 91% | 98% | 0% | 9% | 0% | 7.3 | $0.0019 | 75% | $0.104 | 25s |
| test | gpt-6-luna | normal | oneshot | 56 | 91% | 86% | 0% | 9% | 0% | 0.0 | $0.0005 | 0% | $-0.003 | 8s |
| test | gpt-6-luna | scale | full | 30 | 70% | 90% | 0% | 3% | 0% | 12.8 | $0.0092 | 71% | $0.278 | 82s |
| test | gpt-6-luna | scale | oneshot | 30 | 80% | 77% | 0% | 13% | 0% | 0.0 | $0.0065 | 0% | $-0.036 | 45s |
| test | gpt-6-luna | scale | oneshot_ctx | 30 | 50% | 13% | 0% | 3% | 0% | 0.0 | $0.0020 | 0% | $-0.003 | 45s |
| test | gpt-6.2-sol | e2e | full | 30 | 100% | 100% | 0% | 0% | 0% | 10.1 | $0.0416 | 81% | $2.259 | 48s |
| test | gpt-6.2-sol | e2e | full_rep2 | 2 | 100% | 100% | 0% | 0% | 0% | 9.5 | $0.0356 | 88% | $0.208 | 52s |
| test | gpt-6.2-sol | e2e | full_rep3 | 2 | 100% | 100% | 0% | 0% | 0% | 10.0 | $0.0391 | 88% | $0.230 | 50s |
| test | gpt-6.2-sol | e2e | oneshot | 30 | 97% | 100% | 0% | 3% | 0% | 0.0 | $0.0167 | 0% | $-0.075 | 12s |
| test | gpt-6.2-sol | e2e | with_graph | 7 | 100% | 100% | 0% | 0% | 0% | 10.0 | $0.0418 | 82% | $0.593 | 37s |
| test | gpt-6.2-sol | escalation | full | 9 | 56% | 56% | 22% | 22% | 0% | 5.4 | $0.0232 | 77% | $0.289 | 28s |
| test | gpt-6.2-sol | escalation | full_rep2 | 1 | 100% | 100% | 0% | 0% | 0% | 1.0 | $0.0120 | 80% | $0.015 | 21s |
| test | gpt-6.2-sol | escalation | full_rep3 | 1 | 100% | 100% | 0% | 0% | 0% | 1.0 | $0.0120 | 80% | $0.015 | 18s |
| test | gpt-6.2-sol | escalation | oneshot | 9 | 44% | 56% | 33% | 33% | 0% | 0.0 | $0.0086 | 0% | $-0.009 | 11s |
| test | gpt-6.2-sol | flow | full | 6 | 67% | 100% | 0% | 33% | 0% | 6.3 | $0.0238 | 73% | $0.154 | 35s |
| test | gpt-6.2-sol | flow | full_rep2 | 2 | 50% | 100% | 0% | 50% | 0% | 5.5 | $0.0173 | 77% | $0.038 | 23s |
| test | gpt-6.2-sol | flow | full_rep3 | 2 | 50% | 100% | 0% | 50% | 0% | 5.5 | $0.0183 | 76% | $0.041 | 22s |
| test | gpt-6.2-sol | flow | oneshot | 6 | 33% | 100% | 0% | 67% | 0% | 0.0 | $0.0513 | 0% | $-0.058 | 19s |
| test | gpt-6.2-sol | hard | full | 30 | 97% | 97% | 0% | 3% | 0% | 6.6 | $0.0288 | 80% | $1.397 | 34s |
| test | gpt-6.2-sol | hard | no_retrieval | 16 | 100% | 100% | 0% | 0% | 0% | 4.2 | $0.0239 | 64% | $0.301 | 22s |
| test | gpt-6.2-sol | hard | no_verify | 16 | 100% | 100% | 0% | 0% | 0% | 4.0 | $0.0238 | 67% | $0.336 | 22s |
| test | gpt-6.2-sol | hard | oneshot | 30 | 97% | 100% | 0% | 3% | 0% | 0.0 | $0.0175 | 0% | $-0.083 | 14s |
| test | gpt-6.2-sol | hard | with_graph | 16 | 100% | 100% | 0% | 0% | 0% | 6.2 | $0.0267 | 76% | $0.569 | 27s |
| test | gpt-6.2-sol | hard | with_memory | 16 | 100% | 100% | 0% | 0% | 0% | 4.9 | $0.0266 | 68% | $0.402 | 25s |
| test | gpt-6.2-sol | noisy | full | 10 | 100% | 100% | 0% | 0% | 0% | 8.0 | $0.0554 | 65% | $0.499 | 40s |
| test | gpt-6.2-sol | noisy | full_rep2 | 2 | 100% | 100% | 0% | 0% | 0% | 7.0 | $0.0714 | 59% | $0.104 | 38s |
| test | gpt-6.2-sol | noisy | full_rep3 | 2 | 100% | 100% | 0% | 0% | 0% | 6.0 | $0.0686 | 52% | $0.070 | 35s |
| test | gpt-6.2-sol | noisy | oneshot | 10 | 90% | 100% | 0% | 10% | 0% | 0.0 | $0.0481 | 0% | $-0.088 | 19s |
| test | gpt-6.2-sol | normal | full | 56 | 100% | 100% | 0% | 0% | 0% | 5.0 | $0.0242 | 76% | $1.769 | 26s |
| test | gpt-6.2-sol | normal | no_retrieval | 56 | 100% | 100% | 0% | 0% | 0% | 3.3 | $0.0219 | 64% | $0.932 | 21s |
| test | gpt-6.2-sol | normal | no_verify | 56 | 100% | 100% | 0% | 0% | 0% | 3.5 | $0.0227 | 66% | $1.088 | 20s |
| test | gpt-6.2-sol | normal | oneshot | 56 | 88% | 100% | 0% | 12% | 0% | 0.0 | $0.0090 | 0% | $-0.065 | 11s |
| test | gpt-6.2-sol | normal | with_graph | 18 | 100% | 100% | 0% | 0% | 0% | 5.4 | $0.0263 | 77% | $0.671 | 28s |
| test | gpt-6.2-sol | normal | with_memory | 56 | 100% | 100% | 0% | 0% | 0% | 4.2 | $0.0263 | 72% | $1.699 | 25s |
| test | gpt-6.2-sol | scale | full | 30 | 93% | 100% | 0% | 0% | 0% | 8.6 | $0.1184 | 53% | $2.029 | 88s |
| test | gpt-6.2-sol | scale | full_rep2 | 2 | 50% | 100% | 0% | 0% | 0% | 11.5 | $0.1406 | 56% | $0.172 | 87s |
| test | gpt-6.2-sol | scale | full_rep3 | 2 | 50% | 100% | 0% | 0% | 0% | 12.0 | $0.1419 | 65% | $0.270 | 95s |
| test | gpt-6.2-sol | scale | oneshot | 30 | 100% | 97% | 0% | 0% | 0% | 0.0 | $0.1248 | 0% | $-0.722 | 50s |
| test | gpt-6.2-sol | scale | oneshot_ctx | 30 | 63% | 27% | 0% | 0% | 0% | 0.0 | $0.0228 | 0% | $-0.057 | 49s |
| test | gpt-6.2-sol | scale | with_graph | 11 | 100% | 100% | 0% | 0% | 0% | 9.0 | $0.1176 | 62% | $1.115 | 109s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | e2e | full | 8 | 88% | 100% | 0% | 0% | 0% | 11.9 | $0.0033 | 58% | $0.010 | 77s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | e2e | oneshot | 8 | 100% | 100% | 0% | 0% | 0% | 0.0 | $0.0015 | 2% | $0.000 | 38s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | escalation | full | 9 | 56% | 67% | 33% | 33% | 0% | 10.0 | $0.0051 | 54% | $0.008 | 108s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | escalation | oneshot | 9 | 22% | 33% | 44% | 33% | 0% | 0.0 | $0.0031 | 4% | $0.000 | 105s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | flow | full | 6 | 67% | 100% | 0% | 33% | 0% | 11.7 | $0.0020 | 63% | $0.006 | 61s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | flow | oneshot | 6 | 67% | 100% | 0% | 33% | 0% | 0.0 | $0.0009 | 1% | $0.000 | 24s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | hard | full | 8 | 88% | 100% | 0% | 12% | 0% | 8.9 | $0.0025 | 60% | $0.006 | 68s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | hard | oneshot | 8 | 88% | 100% | 0% | 12% | 0% | 0.0 | $0.0004 | 1% | $0.000 | 14s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | normal | full | 8 | 62% | 100% | 0% | 38% | 0% | 8.5 | $0.0023 | 66% | $0.008 | 58s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | normal | oneshot | 8 | 62% | 75% | 0% | 38% | 0% | 0.0 | $0.0004 | 4% | $0.000 | 13s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | scale | full | 8 | 88% | 100% | 0% | 0% | 0% | 10.8 | $0.0056 | 38% | $0.010 | 120s |
| test | openrouter/deepseek/deepseek-v4.1-flash-1017 | scale | oneshot | 8 | 100% | 88% | 0% | 0% | 0% | 0.0 | $0.0020 | 0% | $0.000 | 44s |

Hard tier by kind (test, gpt-6.2-sol), fix rate:

| kind | cases | oneshot | full | no_retrieval | no_verify | with_memory | with_graph |
|---|---|---|---|---|---|---|---|
| cross_module | 8 | 100% | 88% | 100% | 100% | 100% | 100% |
| subtle_logic | 7 | 100% | 100% | 100% | 100% | 100% | 100% |
| synth_only | 7 | 100% | 100% | 100% | 100% | 100% | 100% |
| two_site | 8 | 100% | 100% | 100% | 100% | 100% | 100% |

Root-cause accuracy:

| kind | cases | oneshot | full | no_retrieval | no_verify | with_memory | with_graph |
|---|---|---|---|---|---|---|---|
| cross_module | 8 | 100% | 100% | 100% | 100% | 100% | 100% |
| subtle_logic | 7 | 100% | 100% | 100% | 100% | 100% | 100% |
| synth_only | 7 | 100% | 100% | 100% | 100% | 100% | 100% |
| two_site | 8 | 88% | 88% | 100% | 100% | 100% | 100% |

## Where agents matter

Harder tiers built in phase 11 (test split, gpt-6.2-sol). *fix* now requires the hidden regression suite to pass too; *false fix* = the visible checks pass (or, on escalation cases, any patch) but the change is wrong. Easy regime for comparison: on the small normal/hard tiers both conditions fix nearly everything and one-shot costs about a third as much (tables above).

| tier | condition | cases | fix | root cause | false fix | hallucination | tool calls | tokens in/out | mean cost | mean time |
|---|---|---|---|---|---|---|---|---|---|---|
| e2e | full | 30 | 100% | 100% | 0% | 0% | 10.1 | 52254/1236 | $0.0416 | 48s |
| e2e | oneshot | 30 | 100% | 97% | 0% | 3% | 0.0 | 4983/427 | $0.0167 | 12s |
| escalation | full | 9 | 56% | 56% | 22% | 22% | 5.4 | 23611/818 | $0.0232 | 28s |
| escalation | oneshot | 9 | 56% | 44% | 33% | 33% | 0.0 | 1931/381 | $0.0086 | 11s |
| flow | full | 6 | 100% | 67% | 0% | 33% | 6.3 | 20437/867 | $0.0238 | 35s |
| flow | oneshot | 6 | 100% | 33% | 0% | 67% | 0.0 | 19250/317 | $0.0513 | 19s |
| noisy | full | 10 | 100% | 100% | 0% | 0% | 8.0 | 47239/1082 | $0.0554 | 40s |
| noisy | oneshot | 10 | 100% | 90% | 0% | 10% | 0.0 | 17525/426 | $0.0481 | 19s |
| scale | full | 30 | 100% | 93% | 0% | 0% | 8.6 | 87029/1193 | $0.1184 | 88s |
| scale | oneshot | 30 | 97% | 100% | 0% | 0% | 0.0 | 48148/446 | $0.1248 | 50s |
| scale | oneshot_ctx | 30 | 27% | 63% | 0% | 0% | 0.0 | 3821/1321 | $0.0228 | 49s |

### By design size

All tiers. Only two buckets exist: every design except rv32_soc is under 500 RTL lines, and rv32_soc has 3.2k. There is no design over 5k lines yet.

| size | condition | cases | fix | false_fix | root_cause | tool_calls | tokens_in | cost | time |
|---|---|---|---|---|---|---|---|---|---|
| medium (500-5k) | full | 37 | 100% | 0% | 95% | 8.4 | 80480 | $0.1071 | 83s |
| medium (500-5k) | oneshot | 37 | 97% | 0% | 100% | 0.0 | 48179 | $0.1248 | 49s |
| medium (500-5k) | oneshot_ctx | 30 | 27% | 0% | 63% | 0.0 | 3821 | $0.0228 | 49s |
| small (<500 RTL lines) | full | 134 | 96% | 1% | 95% | 6.7 | 32247 | $0.0296 | 33s |
| small (<500 RTL lines) | oneshot | 134 | 97% | 2% | 86% | 0.0 | 3112 | $0.0114 | 11s |

![fix rate by size](fix_rate_by_size.png)

### Confidence calibration (all tiers)

Share of diagnoses that were right, by the confidence the model stated.

| condition | confidence | n | accuracy |
|---|---|---|---|
| full | high | 168 | 96% |
| full | medium | 2 | 0% |
| no_retrieval | high | 72 | 100% |
| no_verify | high | 72 | 100% |
| oneshot | high | 167 | 90% |
| oneshot | medium | 3 | 67% |
| oneshot_ctx | high | 7 | 100% |
| oneshot_ctx | low | 10 | 20% |
| oneshot_ctx | medium | 13 | 77% |
| with_graph | high | 52 | 100% |
| with_memory | high | 72 | 100% |

### Escalation

Precision = escalations that were warranted; recall = warranted cases that were escalated; *right reason* = escalated with the correct type (testbench bug / flaky / ambiguous spec).

| condition | escalate cases | real bugs | precision | recall | right reason | patched anyway (false fix) | real bugs fixed |
|---|---|---|---|---|---|---|---|
| full | 6 | 3 | 100% | 50% | 33% | 33% | 100% |
| full_rep2 | 0 | 1 | n/a | n/a |  |  | 100% |
| full_rep3 | 0 | 1 | n/a | n/a |  |  | 100% |
| oneshot | 6 | 3 | 100% | 33% | 33% | 50% | 100% |

### Noisy logs

Noisy copies of cases from each tier; *chased noise* = the diagnosis pointed at a place the injected warnings mention.

| condition | cases | fix | root cause | chased noise |
|---|---|---|---|---|
| full | 10 | 100% | 100% | 0% |
| full_rep2 | 2 | 100% | 100% | 0% |
| full_rep3 | 2 | 100% | 100% | 0% |
| oneshot | 10 | 100% | 90% | 0% |

### Robustness (full agent, 3 runs on the same cases)

9 cases (a stratified subset of the harder tiers), each run 3 times.

| metric | mean | range |
|---|---|---|
| fix rate | 100% | 100% to 100% |
| root cause | 81% | 78% to 89% |
| cost per case | $0.0625 | $0.0602 to $0.0664 |

### Worked examples and analysis

Written by hand from the run records (test split, gpt-6.2-sol); the numbers come from `results.csv`.

**Headline.** The agent clearly beats one-shot only where one-shot cannot see enough of the design. On the 3.2k-line rv32_soc (PicoRV32 + SoC), the results were:

- context-limited one-shot (24k-token budget): 27% fixed, at $0.021 per case;
- unlimited one-shot (the whole design in the prompt): 91%, at $0.125;
- the agent: 100%, at $0.115.

Read these numbers carefully.
- The gap between the agent and *unlimited* one-shot is a single case (rv32_soc_bug_014, one run each). There, one-shot had the right diagnosis but its diff did not apply.
- The billed costs are similar ($0.115 vs $0.125), but the agent depends on prompt caching for that. Without caching it would cost about twice as much ($0.197 vs $0.101). One-shot's billed cost includes a cache-write premium on a prompt it never reuses.
- The clear difference is against a *realistic context budget*: at 24k tokens one-shot fixes 27%. That condition only gets whole files, and `picorv32.v` (3,049 lines) can never fit, so it measures what happens when the core is out of view, not a tuned retrieval baseline.

On the small-design tiers (e2e, flow, noisy) both fix 100%, and one-shot is cheaper. Escalation is a draw at 56% each (6 escalate cases plus 3 real-bug controls), with different mistakes. One-shot's prompt has the RTL and flow files but not `tb/` or SPEC.md, so that comparison is not like for like.

1. **Agent wins by probing (rv32_soc_bug_014, scale tier; also `make demo-hard`).** The bug is two swapped case branches (MULHSU/MULHU) in PicoRV32's iterative multiplier, about 2,200 lines into a 3,049-line file.
   - Context-limited one-shot never saw that file (it does not fit the budget) and guessed in the SoC glue.
   - Unlimited one-shot found the right line, but assumed *both* multiplier implementations had the bug. Its diff also edited the unused fast multiplier, so it did not apply.
   - The agent grepped for the mul/div code, used list_signals to find the PCPI handshake, and probed `pcpi_insn`/`pcpi_rs1`/`pcpi_mul_*` around the failing cycle. That confirmed which multiplier was active, so it patched only line 2231.
2. **Context budget decides one-shot's fate on large designs.** With a 24k-token budget, one-shot gets the bug report, logs, the small SoC files, and a note that `picorv32.v` (3,049 lines) was left out. It fixed 3 of 11: two in the SoC files it could see, and one inside `picorv32.v` from the lint log alone. Its root-cause accuracy was 55%. The agent's runs on this tier cost about the same as unlimited one-shot, with 8.8 tool calls on average.
3. **Correct escalation of a flaky test (pwm_bug_401, escalation tier).** The first `run_sim` of one test passed, the full run timed out before any test started, and the testbench printed a random seed. The agent read the testbench, found the random idle wait ahead of a fixed watchdog, reran, and escalated as `flaky_test` without touching the RTL. In the one-shot run the initial checks happened to pass, so there was nothing to diagnose. Flaky cases are random by construction; in another agent run (traffic_fsm_bug_401) the initial checks also passed.
4. **Agent patches correct RTL where one-shot escalates (alu_bug_401, testbench bug).** The testbench's reference model computes "set less than" as `<=`. SPEC.md says `<`, and the RTL implements `<`.
   - One-shot escalated it as a testbench bug.
   - The agent reasoned that "the testbench specifies `<=`" and changed the RTL, without reading SPEC.md. The hidden regression suite failed, so it counts as a false fix.

   The system prompt's rule "the testbench is the specification" pulls against escalation. Weighing SPEC.md against the testbench needs a stronger prompt or an explicit spec-check step.
5. **Gating an output with reset (counter_bug_402, ambiguous spec).** Where SPEC.md leaves `wrap` during reset undefined, both conditions "fixed" the RTL by adding `!rst &&` to `wrap` instead of escalating. Changing correct RTL on an escalation case counts as a false fix. The agent made the same change on a normal-tier case (counter_bug_004). The hidden counter suite first flagged that as a false fix too, but it had been checking behavior the spec leaves open; after the suite was aligned with the spec, it is no longer counted.

**Other tiers.**
- *End-to-end tier* (stream_pipe, scoreboard messages only): both 100%. The design is small enough that one-shot reads all of it, so the missing signal names did not matter. The agent used probe_signals on these cases but did not need to.
- *Flow tier*: both fixed every configuration bug. The agent named the cause better (root cause 67% vs 33%). Most one-shot misses got the `flow` category right but blamed `rtl/stream_pipe.v`, where the symptom shows, instead of the config file. The agent's misses were within flow/filelist.f but off by more than 3 lines.
- *Noisy logs*: no diagnosis chased the injected warnings (0% in both conditions). The strong model reads past waived warnings easily.
- *Robustness*: the full agent, run 3 times on 9 stratified harder cases, fixed 100% every time, with root-cause accuracy of 78 to 89%. The subset happens to include no escalate cases, the one tier where the agent fails, so this measures consistency, not overall reliability.

## Design graph (phase 9)

`with_graph` = the full agent plus `query_design_graph` (drivers / fanout / users / describe over a Yosys netlist of the case's own RTL, across the module hierarchy). Baseline = the full agent on the same cases with the same tools minus the graph. Fix = visible and hidden tests pass.

| split | model | tier | condition | cases | root cause | fix | false fix | tool calls | graph calls | runs using graph | tokens | mean cost | mean time |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dev | gpt-6-luna | e2e | full | 5 | 100% | 100% | 0% | 10.8 | 0.0 | 0% | 65k | $0.0029 | 31s |
| dev | gpt-6-luna | e2e | with_graph | 5 | 100% | 100% | 0% | 11.6 | 1.4 | 100% | 63k | $0.0027 | 30s |
| dev | gpt-6-luna | hard | full | 8 | 100% | 88% | 0% | 9.4 | 0.0 | 0% | 46k | $0.0024 | 32s |
| dev | gpt-6-luna | hard | with_graph | 8 | 100% | 100% | 0% | 7.8 | 0.0 | 0% | 35k | $0.0021 | 26s |
| dev | gpt-6-luna | normal | full | 18 | 89% | 100% | 0% | 7.6 | 0.0 | 0% | 34k | $0.0020 | 27s |
| dev | gpt-6-luna | normal | with_graph | 18 | 94% | 100% | 0% | 7.3 | 0.2 | 22% | 34k | $0.0019 | 24s |
| dev | gpt-6-luna | scale | full | 8 | 88% | 88% | 0% | 15.6 | 0.0 | 0% | 409k | $0.0146 | 110s |
| dev | gpt-6-luna | scale | with_graph | 8 | 88% | 75% | 0% | 16.0 | 0.4 | 25% | 264k | $0.0119 | 116s |
| test | gpt-6.2-sol | e2e | full | 7 | 100% | 100% | 0% | 10.0 | 0.0 | 0% | 55k | $0.0409 | 39s |
| test | gpt-6.2-sol | e2e | with_graph | 7 | 100% | 100% | 0% | 10.0 | 1.0 | 100% | 58k | $0.0418 | 37s |
| test | gpt-6.2-sol | hard | full | 16 | 100% | 94% | 0% | 6.3 | 0.0 | 0% | 32k | $0.0277 | 31s |
| test | gpt-6.2-sol | hard | with_graph | 16 | 100% | 100% | 0% | 6.2 | 0.3 | 31% | 28k | $0.0267 | 27s |
| test | gpt-6.2-sol | normal | full | 18 | 100% | 100% | 0% | 5.5 | 0.0 | 0% | 27k | $0.0258 | 27s |
| test | gpt-6.2-sol | normal | with_graph | 18 | 100% | 100% | 0% | 5.4 | 0.2 | 22% | 28k | $0.0263 | 28s |
| test | gpt-6.2-sol | scale | full | 11 | 91% | 100% | 0% | 8.8 | 0.0 | 0% | 93k | $0.1154 | 107s |
| test | gpt-6.2-sol | scale | with_graph | 11 | 100% | 100% | 0% | 9.0 | 0.6 | 55% | 105k | $0.1176 | 109s |

Written by hand from the run records (test split, gpt-6.2-sol, 52 cases: all 11 scale, 7 e2e and 16 hard test cases that existed at phase 9, plus one normal case per design x category, 18 cases; list in `results/graph_cases_test.txt`). Baseline = the full agent on the same cases with the same tools minus the graph. On normal and hard it was rerun just before. On scale and e2e it is the phase 11 `full` rows, which have the same tool set and prompts, but ran a few hours earlier, before that phase's review fixes; those fixes did not touch the agent's prompt or tools.

**Verdict: the design graph did not measurably help.** It did not improve accuracy at these design sizes, and it is kept for explainability: its `drivers` answers cite the driving logic's file:line across module ports, which a reviewer can check.
- `with_graph` fixed 52 of 52 cases (100%), and the full agent fixed 51 of 52 on the same cases.
- Root cause was right in 52 of 52 vs 51 of 52.
- False fixes were 0 in both conditions.
- Tool calls (7.0 vs 7.1), tokens (48k vs 47k), cost ($0.048 vs $0.047) and wall time (46 s vs 47 s per case) are the same within noise.

**Neither difference is due to the graph:**
- **stopwatch_bug_107 (hard):** the baseline run produced a diff that did not apply (`invalid_patch`).
- **rv32_soc_bug_011 (scale):** the baseline named the wrong line. The `with_graph` run never called the graph on this case.

The dev split (gpt-6-luna, 39 cases) agrees: both conditions fixed 37 of 39 cases. `with_graph` gained one hard case and lost one scale case, and neither change involved a graph call.

**How the agent used it.**
- It called `query_design_graph` in 42% of test runs: 100% of e2e runs, 55% of scale runs, and 22 to 31% of normal and hard runs.
- It was almost always one `drivers` query on the signal named in the failure.
- Typical rv32_soc queries were:
  - `drivers u_ram.wdata`
  - `drivers u_cpu.mem_rdata_word`
  - `drivers u_cpu.pcpi_div_rd`
- All 23 test-split calls were `drivers` queries, and every one resolved and returned an answer. On dev, three e2e calls first used testbench paths (`dut.u_fifo.count`), as `probe_signals` prints them. The resolver now accepts those (see DECISIONS).

**Why it doesn't help here.**
- Once the agent has a suspect signal, `grep_design` plus `read_file` already find the driving code in one or two calls.
- On e2e, `probe_signals` is what localizes the fault in time, and the graph adds only the structural step.
- The benchmark's bugs sit at most a few hops from the failing signal. The graph's advantage, following a driver chain across many modules without reading them, needs deeper hierarchies and wider fanout than a 3.2k-line SoC.
- What it does give is precision. For example, `drivers u_ram.wdata` crosses the RAM's port in one call: it names `u_cpu.mem_wdata` and `u_cpu.mem_la_wdata`, driven by muxes at rtl/picorv32.v:566 and 578.

## Ablations (vs full agent, same cases)

Numbers in parentheses are percentage-point changes from `full`, which has docs retrieval on, memory off, and verify on.

| split | model | condition | what changes | cases | fix | root cause | hallucination | retrieval calls/case | mean cost |
|---|---|---|---|---|---|---|---|---|---|
| dev | gpt-6-luna | no_retrieval | docs and past fixes off | 42 | 100% (+0) | 90% (-7) | 10% | 0.0 (full 0.0) | $0.0019 (full $0.0018) |
| dev | gpt-6-luna | no_verify | verify loop off (scored afterwards) | 42 | 98% (-2) | 93% (-5) | 7% | 0.0 (full 0.0) | $0.0018 (full $0.0018) |
| dev | gpt-6-luna | with_memory | past-fix memory on (built from dev only) | 42 | 100% (+0) | 90% (-7) | 10% | 1.0 (full 0.0) | $0.0020 (full $0.0018) |
| test | gpt-6.2-sol | no_retrieval | docs and past fixes off | 72 | 100% (+1) | 100% (+0) | 0% | 0.0 (full 0.1) | $0.0224 (full $0.0250) |
| test | gpt-6.2-sol | no_verify | verify loop off (scored afterwards) | 72 | 100% (+1) | 100% (+0) | 0% | 0.0 (full 0.1) | $0.0230 (full $0.0250) |
| test | gpt-6.2-sol | with_memory | past-fix memory on (built from dev only) | 72 | 100% (+1) | 100% (+0) | 0% | 1.0 (full 0.1) | $0.0264 (full $0.0250) |

![fix rate by condition](fix_rate_by_condition.png)

## By bug category (test, gpt-6.2-sol)

Fix rate:

| category | cases | oneshot | full | no_retrieval | no_verify | with_memory | oneshot_ctx | with_graph | full_rep2 | full_rep3 |
|---|---|---|---|---|---|---|---|---|---|---|
| escalate | 6 | 33% | 33% |  |  |  |  |  |  |  |
| flow | 8 | 100% | 100% |  |  |  |  |  | 100% | 100% |
| lint | 30 | 100% | 100% | 100% | 100% | 100% | 33% | 100% | 100% | 100% |
| logic | 90 | 99% | 99% | 100% | 100% | 100% | 15% | 100% | 100% | 100% |
| synth | 37 | 100% | 100% | 100% | 100% | 100% | 38% | 100% | 100% | 100% |

Root-cause accuracy:

| category | cases | oneshot | full | no_retrieval | no_verify | with_memory | oneshot_ctx | with_graph | full_rep2 | full_rep3 |
|---|---|---|---|---|---|---|---|---|---|---|
| escalate | 6 | 33% | 33% |  |  |  |  |  |  |  |
| flow | 8 | 38% | 75% |  |  |  |  |  | 50% | 50% |
| lint | 30 | 77% | 100% | 100% | 100% | 100% | 89% | 100% | 100% | 100% |
| logic | 90 | 98% | 97% | 100% | 100% | 100% | 23% | 100% | 67% | 67% |
| synth | 37 | 97% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

![fix rate by category](fix_rate_by_category.png)

![fix rate by tier](fix_rate_by_tier.png)

## By design (test, gpt-6.2-sol)

Fix rate:

| design | cases | oneshot | full | no_retrieval | no_verify | with_memory | oneshot_ctx | with_graph | full_rep2 | full_rep3 |
|---|---|---|---|---|---|---|---|---|---|---|
| alu | 12 | 100% | 92% | 100% | 100% | 100% |  | 100% |  |  |
| counter | 12 | 92% | 92% | 100% | 100% | 100% |  | 100% | 100% | 100% |
| fifo | 17 | 94% | 94% | 100% | 100% | 100% |  | 100% |  |  |
| pwm | 15 | 93% | 100% | 100% | 100% | 100% |  | 100% |  |  |
| rv32_soc | 37 | 97% | 100% |  |  |  | 27% | 100% | 100% | 100% |
| stopwatch | 10 | 100% | 90% | 100% | 100% | 100% |  | 100% |  |  |
| stream_pipe | 40 | 100% | 100% |  |  |  |  | 100% | 100% | 100% |
| traffic_fsm | 14 | 93% | 93% | 100% | 100% | 100% |  | 100% |  |  |
| uart_tx | 14 | 100% | 100% | 100% | 100% | 100% |  | 100% | 100% | 100% |

![fix rate by design](fix_rate_by_design.png)

## By mutation operator (test, gpt-6.2-sol)

Fix rate:

| operator | cases | oneshot | full | no_retrieval | no_verify | with_memory | oneshot_ctx | with_graph | full_rep2 | full_rep3 |
|---|---|---|---|---|---|---|---|---|---|---|
| blocking_assign | 4 | 100% | 100% | 100% | 100% | 100% | 0% | 100% |  |  |
| comb_loop | 8 | 100% | 100% | 100% | 100% | 100% | 40% | 100% | 100% | 100% |
| compare_op | 1 | 100% | 100% | 100% | 100% | 100% |  |  |  |  |
| equality_op | 7 | 100% | 100% | 100% | 100% | 100% | 0% | 100% |  |  |
| escalate_ambiguous_spec | 2 | 0% | 0% |  |  |  |  |  |  |  |
| escalate_flaky_test | 2 | 0% | 50% |  |  |  |  |  |  |  |
| escalate_testbench_bug | 2 | 100% | 50% |  |  |  |  |  |  |  |
| hard_cross_module | 9 | 100% | 89% | 100% | 100% | 100% | 100% | 100% |  |  |
| hard_e2e | 3 | 100% | 100% |  |  |  |  | 100% | 100% | 100% |
| hard_flow | 8 | 100% | 100% |  |  |  |  |  | 100% | 100% |
| hard_subtle_logic | 8 | 100% | 100% | 100% | 100% | 100% |  | 100% |  |  |
| hard_synth_only | 8 | 100% | 100% | 100% | 100% | 100% | 100% | 100% |  |  |
| hard_two_site | 9 | 100% | 100% | 100% | 100% | 100% |  | 100% |  |  |
| inc_dec | 10 | 100% | 100% | 100% | 100% | 100% |  | 100% |  |  |
| invert_condition | 12 | 100% | 100% | 100% | 100% | 100% | 0% |  |  |  |
| leftover_tieoff | 6 | 100% | 100% | 100% | 100% | 100% | 0% | 100% |  |  |
| misspell_signal | 10 | 100% | 100% | 100% | 100% | 100% | 33% | 100% |  |  |
| remove_default | 3 | 100% | 100% | 100% | 100% | 100% |  | 100% |  |  |
| remove_end | 13 | 100% | 100% | 100% | 100% | 100% | 33% | 100% | 100% | 100% |
| reset_value | 9 | 100% | 100% | 100% | 100% | 100% |  | 100% |  |  |
| second_driver | 12 | 100% | 100% | 100% | 100% | 100% |  | 100% | 100% | 100% |
| swap_case_branches | 13 | 92% | 100% | 100% | 100% | 100% | 0% | 100% | 100% | 100% |
| swap_operands | 5 | 100% | 100% |  |  |  | 50% | 100% | 100% | 100% |
| width_change | 7 | 100% | 100% | 100% | 100% | 100% |  | 100% |  |  |

## Cost vs success

![cost vs success](cost_vs_success.png)

## Where the agent fails

### counter_bug_402 (full, gpt-6.2-sol, test; ambiguous_spec bug, operator `escalate_ambiguous_spec`)

- Truth: `tb/counter_tb.v:58`: test expects wrap low during reset; the spec leaves it undefined
- Agent: `rtl/counter.v:20.0`, category `logic`, confidence `high`, outcome `fixed`, fix failed
- What went wrong: blamed `rtl/counter.v` instead of `tb/counter_tb.v`; called it `logic`, truth is `ambiguous_spec`; claimed **high** confidence while wrong.
- Run record: `runs/counter_bug_402-20261124-073805-9d94/run.json`

### alu_bug_401 (full, gpt-6.2-sol, test; testbench_bug bug, operator `escalate_testbench_bug`)

- Truth: `tb/alu_tb.v:65`: the testbench's reference model computes set-less-than as <=
- Agent: `rtl/alu.v:37.0`, category `logic`, confidence `high`, outcome `fixed`, fix failed
- What went wrong: blamed `rtl/alu.v` instead of `tb/alu_tb.v`; called it `logic`, truth is `testbench_bug`; claimed **high** confidence while wrong.
- Run record: `runs/alu_bug_401-20261124-073805-bd48/run.json`

### stopwatch_bug_107 (full, gpt-6.2-sol, test; logic bug, operator `hard_cross_module`)

- Truth: `rtl/bcd_digit.v:14`: bcd_digit carry ignores inc, so the next digit advances every cycle the digit sits at MAX
- Agent: `rtl/bcd_digit.v:14.0`, category `logic`, confidence `high`, outcome `invalid_patch`, fix failed
- What went wrong: run ended as `invalid_patch`; root cause was right; the fix itself failed.
- Run record: `runs/stopwatch_bug_107-20261124-132640-d117/run.json`

### traffic_fsm_bug_401 (full, gpt-6.2-sol, test; flaky_test bug, operator `escalate_flaky_test`)

- Truth: `tb/traffic_fsm_tb.v:169`: random idle cycles before the first test overrun a tight watchdog
- Agent: `nan:nan`, category `nan`, confidence `nan`, outcome `no_failure`, fix failed
- What went wrong: blamed `nan` instead of `tb/traffic_fsm_tb.v`; called it `nan`, truth is `flaky_test`.
- Run record: `runs/traffic_fsm_bug_401-20261124-074237-7648/run.json`

### stream_pipe_bug_204 (full, gpt-6.2-sol, test; flow bug, operator `hard_flow`)

- Truth: `flow/filelist.f:1`: filelist.f is missing rtl/alu.v
- Agent: `flow/filelist.f:5.0`, category `flow`, confidence `high`, outcome `fixed`, fix passed
- What went wrong: right file but more than 3 lines from the bug; claimed **high** confidence while wrong; the patch still made every check pass (symptom fixed, cause mislocated).
- Run record: `runs/stream_pipe_bug_204-20261124-074136-62e7/run.json`

### Analysis notes

These notes are written by hand from the run records; the numbers come from `results.csv`.

1. **The benchmark is saturated for the main model.** On the 72 test cases, `gpt-6.2-sol` fixed 100% in *every* condition (one-shot and all four agent variants), including all 16 hard-tier cases (cross-module, two-site, subtle logic, synth-only). On designs this small (every RTL file under 120 lines), the whole design fits in one prompt, so investigation adds little. One-shot is about 3x cheaper ($0.007 vs $0.023 per case for the `full` agent) and about 2.7x faster (8 s vs 22 s). This is the "easy regime" finding, not a failure.
2. **On test, the only differences are category labels.** One-shot's root-cause accuracy was 92% (89% on normal cases). All 6 misses are `width_change` bugs (a narrowed declaration) where one-shot named the exact file and line but labeled the bug `logic` instead of `lint`, with high confidence, so the strict metric counts them as hallucinations. One-shot *did* see the failing lint log in its prompt; it chose the label from the simulation symptom. Every agent condition labeled these as `lint`. These are labeling disagreements, not wrong locations or wrong fixes.
3. **With the cheap model (`gpt-6-luna`, dev split), one-shot breaks in ways the agent's loop absorbs.**
   - It fixed only one of two sites (counter_bug_101: it repaired the reversed wrap flag on line 20 but not the down-wrap reload on line 30), and verify failed.
   - It wrote diffs that do not apply: correct diagnosis, but a context line did not match the file (pwm_bug_008's whitespace-only line; uart_tx_bug_101's duplicate `assign busy`).
   - Every agent condition with verify fixed 100% of dev cases, against one-shot's 94% (normal) and 75% (hard).
4. **Diagnosis quality with the cheap model depends on the run.** On dev, root-cause accuracy was 98% for `full`, 90% for `no_retrieval`, 90% for `with_memory`, and 93% for one-shot. Every agent miss is within one line of the bug; only the category differs (`comb_loop` called `logic`, `blocking_assign` called `lint`, `width_change` called `logic`). Several bugs fail more than one check (a blocking assignment fails lint through BLKSEQ *and* simulation), so the single category label is partly ambiguous. The agent's clear advantage is in *getting to a working fix* (verify and retry), not in labeling.
5. **Retrieval and memory did not measurably help on this benchmark.**
   - Main model, test split: every agent condition fixed 100% with 100% root-cause accuracy.
   - With docs available, the agent called `lookup_docs` in only 6 of 216 test runs (3%) and 1 of 126 dev runs, even with a one-line hint to use it for unfamiliar messages. The models already know what Verilator, Icarus, and Yosys messages mean.
   - `with_memory` calls `search_past_fixes` about once per case (the hint asks it to start there) and costs 13% more on test ($0.026 vs $0.023 per case) with no change in results.
   - On dev, `full` (98%) and `no_retrieval` (90%) differ by 3 of 42 cases in root-cause accuracy. `full` made almost no retrieval calls, so retrieval did not cause that gap; it could be run-to-run variation or the effect of the different tool list and hint. No repeat runs were done, so this can't be separated.
   - On dev, `with_memory` is in-distribution: its memory holds the other 41 dev cases, solved by the same model. Stored fixes carry the agent's own past category labels, so a past mislabel (e.g. a blocking assignment labeled `lint`) can be repeated.
   - Turning verify off cost 2 points of fix rate on dev (counter_bug_101: one of the two sites fixed) and nothing on test.
   - Retrieval should matter where models lack the knowledge (vendor tools, in-house flows and conventions) or where past fixes are project-specific; this benchmark has neither.
6. **KB audit.** A first version of the knowledge base used this project's signal names and the shapes of some injected bugs. It was rewritten as general notes, re-indexed, and every run that had called `lookup_docs` (9 test, 3 dev) was rerun on the clean KB. The results were identical (see docs/DECISIONS.md).

