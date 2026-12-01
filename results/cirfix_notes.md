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
