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
