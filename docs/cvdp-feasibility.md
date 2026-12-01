# Feasibility note: running CVDP's debugging category in FlowMedic (phase 12.6, not implemented)

Source: the CVDP paper (NVIDIA, arXiv 2506.14074 v1). Only part of the paper's text was read verbatim; facts marked *(summary)* come from a model-extracted summary of the rest and should be checked against the paper and the repository (github.com/NVlabs/cvdp_benchmark) before any work starts.

**What the category is**
- Category cid16 is "Design Verification - Debugging / Bug Fixing".
- Table 1 lists 36 non-agentic and 11 agentic problems after filtering. The unfiltered counts are 101 and 30 *(summary)*.
- A problem gives buggy RTL plus a testbench, and expects fixed RTL *(summary)*.
- Each datapoint has a hidden test harness, "typically a CocoTB ... simulation script", and a golden reference solution that models never see.

**Toolchain fit**
- CVDP uses open-source tools "where possible", naming Icarus Verilog simulation, Yosys synthesis and Verilator linting. Those are the three tools already in our `flowmedic-tools` container.
- Only cid12-14 are said to need a commercial simulator (Cadence Xcelium), and cid16 is not among them. The paper does not name cid16's simulator, so some problems may still need it; check per problem.
- The testbenches are SystemVerilog. Icarus 12 handles common SystemVerilog-for-testbench constructs, but not UVM or full SystemVerilog assertions. One failure label mentions "misplaced SVA", which suggests some problems use assertions. Expect a fraction of the problems to be excluded, as with CirFix (18 of 32 ran).

**Licensing and contamination**
- The paper calls the dataset publicly available, but its license and access terms are not stated on the page.
- Another source reports that the public release withholds reference solutions to limit training contamination.
- Both points need checking in the repository before vendoring or fetching anything.

**What it would take**
1. A fetch script pinned to a CVDP release, like `scripts/fetch_cirfix.sh`.
2. A converter in the style of `flowmedic/cirfix.py`. CVDP's cocotb harnesses need Python plus cocotb inside the container, which means adding one apt or pip layer to the Docker image.
3. A pass/fail adapter from cocotb results to our TEST/ALL TESTS PASSED format.
4. Ground truth: CVDP's reference patches, where available, as answers. Hidden tests could reuse the CirFix differential approach when a reference RTL exists.
5. A run of the existing 2x2 conditions on the 47 filtered debugging problems.

**Estimate:** 1-2 days of work, mostly the cocotb adapter and per-problem exclusions, plus about $3-5 of API spend at current per-case costs.

**Verdict:** feasible, and the most natural next external benchmark. It is not implemented here (the phase 12 spec made it optional).
