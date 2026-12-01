# FlowMedic, inside out

A reference for designing a UI on top of FlowMedic. It covers what the project is, how it is built, all the data it has, what can be computed on demand, and what a user can do. Numbers are from the repo as of 2026-11-27.

---

## 1. What it is, in one paragraph

Chip designs are written in Verilog and checked by tools (lint, simulation, synthesis). When a check fails, an engineer normally digs through logs and waveforms to find the bug. **FlowMedic is an AI agent that does that investigation**: it reruns the failing checks, reads the design, probes signal values, states a root cause with evidence and a confidence level, writes a small fix, reruns every check to prove the fix, and then **waits for a human to approve**. Approval puts the fix on a Git branch. Alongside the agent is a **benchmark of 249 planted bugs** with hidden answers, used to measure how often the agent is right, how much it costs, and how it compares to simply pasting the design into a big model.

**Who would use it:** a chip/verification engineer who comes in each morning to a pile of overnight failures and wants to know which ones the agent already fixed, whether to trust each fix, and which ones need a person.

---

## 2. How it is built

```
designs/ ──► bench/ (planted bugs) ──► agent run ──► runs/<run_id>/ ──► server API ──► UI
                                         │                               ▲
              Docker container with      │ calls tools over MCP          │ results/results.csv
              Verilator, Icarus, Yosys ◄─┘                               │ (benchmark scores)
```

### 2.1 The tools layer
- **EDA tools run only inside a Docker container** (`flowmedic/docker.py`): Verilator (lint), Icarus Verilog (simulation), Yosys (synthesis). One container per checkout.
- **`flowmedic/checks.py`** runs the three checks and returns `{ok, summary, log_path}` for each, plus the list of failed tests.
- **`flowmedic/tools.py`** defines the agent's tools:

| Tool | What it does |
|---|---|
| `run_lint` | Lint the design or one file |
| `run_sim` | Simulate all tests or one test |
| `run_synth` | Synthesize; latches, multiple drivers and loops count as failures |
| `read_file` | Numbered lines of a file |
| `grep_design` | Regex search over rtl/, tb/, flow/ |
| `list_files` | Files, line counts, and whether the agent may edit them |
| `list_signals` | A module's ports, nets, instances |
| `probe_signals` | Rerun the simulation and show internal signal values per cycle in a window |
| `lookup_docs` | Search a knowledge base of tool messages and Verilog pitfalls |
| `search_past_fixes` | Find similar previously fixed bugs (memory) |
| `query_design_graph` | "What drives this signal?" across the module hierarchy |

- Safety rules built into the tools: the agent may only edit `rtl/` and `flow/`; the testbench (`tb/`) is read-only; paths can't escape the run's copy.
- **`flowmedic/mcp_server.py`** serves these tools over MCP (the agent calls them as an MCP client).

### 2.2 The agent
A LangGraph state machine (`flowmedic/agent/graph.py`, `nodes.py`, `prompts.py`) with fixed steps:

```
setup_run → run_checks → plan → investigate → diagnose → propose_fix → verify → human_review → record
                │ (no failure)                    │ (escalate)        │ (fails) ↺ back to investigate
                └──────────────► record ◄─────────┘
```

- **plan:** a short written plan from the failure.
- **investigate:** a tool-calling loop (max steps configurable, 12 by default).
- **diagnose:** a structured diagnosis: root cause, file, line, category, evidence list, confidence (high/medium/low), action (`fix` or `escalate`), and an escalation reason if any.
- **propose_fix:** a unified diff.
- **verify:** applies the fix on branch `flowmedic/fix-<case>`, reruns all checks (several seeds when the testbench takes a seed). On failure it goes back to investigate (bounded attempts).
- **human_review:** waits for approve, reject or escalate. Live runs can be steered, paused before the fix is applied, or stopped.
- **record:** writes `run.json`.

Models: OpenAI by default (cheap `gpt-6-luna`, big `gpt-6.2-sol`), Anthropic and OpenRouter optional (`flowmedic/llm.py`). A spending cap (`FLOWMEDIC_MAX_USD`) is enforced. Prompt caching is used and its savings are tracked.

**Every step emits an event** (`flowmedic/events.py`) to `runs/<run_id>/events.jsonl`. That event log is what the terminal replays and the UI timeline are built from.

### 2.3 Supporting pieces
- **Memory and retrieval** (`memory.py`): SQLite knowledge base plus past fixes from the dev split.
- **Design graph** (`design_graph.py`): signal-driver graph across modules; used by the agent and by the UI's Graph tab.
- **Escalation** (`escalation.py`): a tier of bugs where the right answer is "a human should look", not a fix.
- **Baseline** (`baseline.py`): the one-shot comparison, where the whole design goes into one prompt and one diff comes back.
- **Benchmark builder** (`inject.py`, `mutations.py`, `hard_cases.py`, `noise.py`, `hidden_tb/`): plants bugs, writes hidden answers and hidden regression tests.
- **Scoring and eval** (`score.py`, `eval.py`, `report.py`): runs conditions × models × cases, scores each run against hidden answers, writes `results/results.csv` and `results/report.md`.
- **CirFix** (`cirfix.py`): 18 runnable bugs from an outside benchmark that we did not plant.
- **CLI** (`cli.py`): `flowmedic check <case>`, `flowmedic debug <case>`, `flowmedic tool ...`.

### 2.4 The server and UI
- **FastAPI** in `flowmedic/server/` (binds to 127.0.0.1:8765): reads run folders, results.csv and a SQLite store; runs live agent runs in-process; computes waveforms and graphs on demand via Docker.
- **UI** in `ui/`: Vite, React, TypeScript, Tailwind, Radix, React Flow + ELK (graph), CodeMirror (code). Tested with Playwright and Vitest.

---

## 3. The data

### 3.1 Designs (9) — `designs/<name>/`
Each has `rtl/` (the design), `tb/` (testbench), `design.yaml` (top module, files, named tests), `flow/` (filelist, params, synthesis script).

| Design | What it is | RTL lines |
|---|---|---|
| counter | counter | 35 |
| pwm | PWM signal generator | 35 |
| alu | arithmetic/logic unit | 44 |
| fifo | FIFO buffer | 51 |
| traffic_fsm | traffic-light state machine | 66 |
| uart_tx | serial transmitter | 76 |
| stopwatch | stopwatch | 77 |
| stream_pipe | multi-stage streaming pipeline | 227 |
| rv32_soc | PicoRV32 RISC-V CPU system-on-chip | 3,169 |

### 3.2 Benchmark cases (249) — `bench/`
- **Splits:** `dev` 78 cases (for developing), `test` 171 cases (for final numbers). Plus 18 CirFix cases.
- **Each case** (`bench/<split>/<case_id>/`): a full copy of a design with one planted bug, plus `BUG_REPORT.md` (just "`make check` failed on design X").
- **Tiers:** normal, hard, scale (the 3.2k-line SoC), e2e (end to end), flow (bug in the build config, not the Verilog), escalation (should be handed to a human), noisy (extra misleading warnings).
- **Categories:** logic, lint, synth, flow, escalate.
- **Hidden answers** (`bench/_answers/`): true file, line, category, description. **Never read or shown by the UI.** Only scoring code reads them.
- `bench/manifest.csv`: case_id, split, design, category, tier.

### 3.3 Runs (about 2,258 on this machine, 1.5 GB) — `runs/<run_id>/`
Run ID format: `<case_id>-<YYYYMMDD>-<HHMMSS>-<4 hex>`. One folder per agent or baseline run:

| File | Contents |
|---|---|
| `events.jsonl` | Every step, timestamped (see 3.4) |
| `run.json` | The final record (see below) |
| `logs/` | lint.log, sim.log, synth.log, per-test sim logs. Scoring logs (`hidden*.log`) exist on disk but are never served |
| `work/` | A Git copy of the case; the fix branch lives here |
| `probe/` | Waveform dumps from `probe_signals` |
| `review.json` | The engineer's decision and note (live runs) |
| `control.json` | Live controls: stop, pause before apply, steering notes |

**`run.json` fields:** run_id, case_id, case_path, condition, model, reasoning_effort, settings (max_steps, auto_approve, use_verify, tools_mode), tools, initial_checks, plan, tool_calls (tool, args, ok, summary), findings, diagnosis, diff, patch_error, cheating (tried to edit the testbench), attempts, verify (ok, branch, commit, seeds), final_checks, review, outcome, reason, llm_calls, usage, wall_s.

**Usage block:** llm_calls, input_tokens, cached_tokens, cache_write_tokens, output_tokens, cost_usd, cache_savings_usd.

**Outcomes:** `fixed`, `not_fixed`, `invalid_patch` (the diff didn't apply), `unverified` (verify step off), `escalated`, `no_failure`.

**What ships in a fresh clone:** only 8 runs (`traces/ui_runs.tar.gz`, unpacked by `make ui-runs`) plus 3 terminal demo traces (`traces/demo*.json`). The other runs are local only. results.csv covers all of them.

### 3.4 Event types (the live and replay feed)
A typical run has about 40 events. Every event has `type` and `t` (seconds since start).

| type | Payload |
|---|---|
| `run_start` | case_id, run_id, model, tools_mode |
| `node_start` | node name, attempt number, running usage |
| `checks` | lint/sim/synth results with summaries and log paths, failed test names |
| `plan` | the plan text |
| `tool_call` | tool, args, step number, running usage |
| `tool_result` | tool, ok, one-line summary |
| `info` | free text |
| `diagnosis` | the diagnosis object (root cause, file, line, category, evidence[], confidence, action, escalation) |
| `diff` | the proposed diff, or a patch error |
| `verify` | ok, branch, commit, check results, seeds |
| `review` | the decision |
| `done` | outcome, reason, usage totals, tool call count, wall time |

Example diagnosis (rv32_soc_bug_014): *"The PicoRV32 multiplier decoders swap MULHSU and MULHU…"*, file `rtl/picorv32.v`, line 2231, three evidence lines, confidence high, 75 s, $0.13, 12 tool calls.

### 3.5 Benchmark results — `results/`
- **`results.csv`: 1,646 scored runs**, one row per (case, condition, model).
  - Identity: case_id, condition, model, split, tier, design, category, run_id, timestamp.
  - Outcome and score: outcome, fix_success, visible_fix, hidden_pass, false_fix (visible checks pass but hidden tests fail), hidden_failed (categories only), root_cause_correct, hallucination, cheating, chased_noise, escalated, escalation_correct, gt_action.
  - Prediction vs truth: confidence, pred_file/line/category, true_file/line/category, true_locations, operator, kind, true_description. *(Truth columns come from hidden answers. The UI only shows outcome labels from these.)*
  - Cost and effort: attempts, tool_calls, llm_calls, input/cached/cache_write/output tokens, cost_usd, cache_savings_usd, wall_s, retrieval_calls, graph_calls.
- Breakdown:
  - by split: test 1,198 · dev 376 · cirfix 72
  - by condition: oneshot 544 · full agent 544 · no_retrieval 114 · no_verify 114 · with_memory 114 · with_graph 91 · oneshot with 24k context 68 · repeats
  - by model: gpt-6-luna 756 · gpt-6.2-sol 694 · claude-sonnet-5-5 98 · deepseek 98
  - by outcome: fixed 1,367 · unverified 114 · invalid_patch 89 · escalated 40 · not_fixed 33
- **`report.md`** (full write-up) plus charts: fix rate by tier/category/design/size/condition, cost vs success, cheap vs big Pareto, extra models.
- **Headline:** the cheap model in the agent matches the big model's one-shot fix rate within error bars on every tier, at 5–14× lower cost. With a 24k-token context limit, one-shot drops to 13–27% on the SoC while the agent holds 90%.
- **Calibration:** per tier and confidence level, how often a diagnosis was right (e.g. "high confidence on normal tier: right 84 of 90 times").
- Total spend across all runs: about $40.

### 3.6 The engineer's store — SQLite
- **Audit log:** every engineer action (start, steer, stop, approve, reject, escalate, triage) with who and when.
- **Triage state** (rebuilt from the audit log): per case owner, duplicate_of, waived, comments, bin override.
- **Approved bins:** failure signatures with an approved fix, used to mark regressions.

### 3.7 Derived per case in the queue
Each queue row: case_id, design, tier, split, latest run_id, outcome, model, confidence, **stage** (which check failed first: lint, sim, synth, flow), **signature** (normalized error text, numbers replaced with N), **bin** (signature group), **tag** (NEW, REGRESSED, …), first_seen, last_run, number of runs, age, owner, waived, duplicate_of, comment count.

---

## 4. Computed on demand (needs Docker)

| What | Endpoint | Returns |
|---|---|---|
| Waveform window | `/api/runs/{id}/waveform?signals&start&end` | per-signal values per cycle, widths |
| Where a wrong value first appeared | `/api/runs/{id}/origin?signal&value&before` | the cycle (e.g. 2496 when the test only checked at 5700) |
| Who drives a signal | `/api/runs/{id}/driver?signal` | file, line, declaration |
| Design graph around the bug | `/api/runs/{id}/graph?k` | nodes and edges (max 12 nodes), the agent's path |
| Cell count before/after | `/api/runs/{id}/cells` | Yosys cell-count delta |
| Git blame on the buggy lines | `/api/runs/{id}/blame` | who last changed them |
| A file, before or after the fix | `/api/runs/{id}/file?path&rev=base|fix` | text |
| A log | `/api/runs/{id}/log/{name}` | text |
| Export | `/api/runs/{id}/export` | zip: logs, diagnosis, diff, waveform CSVs |

## 5. What a user can do (actions)

| Action | Endpoint | Inputs |
|---|---|---|
| Start a live run | `POST /api/live` | case_id, model (`dev` cheap or main), seeds 1–8 |
| Watch it | `GET /api/runs/{id}/stream` | server-sent events, same types as 3.4 |
| Steer, pause, stop | `POST /api/runs/{id}/control` | steer text (≤500 chars), pause_before_apply, stop |
| Decide | `POST /api/runs/{id}/review` | decision approve / reject / escalate, note. Approve is refused unless the review gate allows it |
| Triage | `POST /api/triage` | action assign / duplicate / waive / unwaive / comment / rebin, case_ids, value |

## 6. Read endpoints

| Endpoint | Gives |
|---|---|
| `/api/queue` | all queue rows (3.7) |
| `/api/runs/{id}` | everything for one run: case, record, events, first failure, probes, calibration, review gate, public score, false-fix view, consulted items, engineer decision, logs list |
| `/api/bins` | failures grouped by signature |
| `/api/audit` | audit entries, spend by model, scope statement |
| `/api/results` | tier stats, calibration, CirFix, totals |
| `/api/explorer` | every case × condition with outcome labels |
| `/api/compare/{case}` | one-shot vs agent on the same case |
| `/api/replays` | the recorded terminal demo traces |
| `/api/triage/{case}` | one case's triage state |

### The review gate (from `/api/runs/{id}`)
A checklist, each item ok / pending / fail / info:
- Reproduced (the failure happened before the fix)
- Fix verified (on N of N seeds, or deterministic)
- Visible testbench: X newly passing, Y newly failing
- Lint clean after the fix (was failing/clean)
- Yosys cell-count delta (on request)
- Blast radius: files, +/- lines, modules touched
- Testbench untouched

Plus **"Not verified"**, a list that is never empty: timing, real-library area and power, gate-level sim, formal, CDC/RDC, other configurations, hidden regression suites, constructs Icarus cannot parse, other seeds.

`can_approve` is true only for a live run awaiting review with reproduction and verification both ok. Replays and finished runs can never be approved.

---

## 7. Rules any UI must keep
- Never read or show `bench/_answers` or scoring logs (`hidden*.log`). Show only outcome labels and hidden-test categories.
- Approve only when the gate allows. Replays are read-only.
- Everything runs locally (127.0.0.1); the only outside calls are to the model API during live runs.
- Live runs cost money (about $0.002 for a small case on the cheap model; around $0.13 for the SoC on the big one) and respect the spending cap.
- Waveform, graph, origin, driver and cells need Docker running; everything else works offline.

## 8. The current UI, for reference
The V3 review UI: one window with a navigator (inbox statuses, designs, Performance, Audit), the failure queue (grouped by signature), the workspace and a review inspector. Case screens: Investigation, Waveform + Source, Repair review, Live, Escalation; plus Performance (with the agent vs. one-shot comparison) and Audit. Screenshots are in `docs/screenshots/v3/`; the deviations from the design package are in `docs/DECISIONS.md`.
