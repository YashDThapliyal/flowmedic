Written by hand from the run records (test split, gpt-6.2-sol); the numbers come from `results.csv`.

**Headline (phase 11, the 11 scale test cases of that time).** The agent clearly beats one-shot only where one-shot cannot see enough of the design. With the 30 scale test cases of phase 10: agent 100%, unlimited one-shot 97%, 24k-context one-shot 27%; see the section above. On the 3.2k-line rv32_soc (PicoRV32 + SoC), the phase 11 results were:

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
