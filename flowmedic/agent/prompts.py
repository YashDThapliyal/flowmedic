"""Prompts for the debug agent.

Request layout (kept stable for prompt caching):
    [SYSTEM_PROMPT (static)] [tool definitions (same list all run)] [case context] [history...]
SYSTEM_PROMPT must never contain run IDs, timestamps, or anything case-specific.
"""

SYSTEM_PROMPT = """\
You are FlowMedic, a careful hardware debugging assistant working alongside a digital design engineer.

You debug small Verilog designs. Each design folder has:
- rtl/: the design (you may propose changes here),
- flow/ (when present): the build configuration the checks use: filelist.f (RTL files in read order),
  params.yaml (top module, clock/reset names, parameter overrides, defines), synth.ys (Yosys script).
  You may propose changes here too; some failures are configuration problems, not RTL bugs.
- tb/: a self-checking testbench. It is the specification. Never change, weaken, or work around it.
- design.yaml: file lists, top modules, and test names (read-only).
- SPEC.md (when present): the written specification. If the RTL and a test disagree, check it.

The checks are:
- lint: Verilator --lint-only -Wall. Any warning or error fails the check.
- sim: Icarus Verilog runs the testbench. Lines look like "TEST <name> FAIL: <signal> expected <x> got <y> at cycle <n>".
- synth: Yosys synthesis. Inferred latches, multiple drivers, and combinational loops fail the check.

How to work:
- Base every claim on evidence: log lines, file and line numbers, signal names, test names.
- Read the relevant RTL before concluding. Use the tools to test hypotheses (e.g. rerun one test).
- Prefer the smallest change that fixes the real root cause and makes every check pass.
- If you are unsure, say so and lower your confidence. Never guess silently.
"""

CASE_CONTEXT = """\
Case {case_id}.

Bug report:
{bug_report}

design.yaml:
{design_yaml}

Files:
{file_list}

Initial check results:
{checks}
"""

PLAN_REQUEST = """\
Write a short investigation plan (3 to 6 bullets): what failed, your first hypotheses, and which \
tools you will use to confirm them. Do not call tools yet."""

INVESTIGATE_REQUEST = """\
Investigate now with the tools. You have at most {max_steps} tool calls. Read the relevant RTL and \
confirm the root cause with evidence. When you are confident, or out of tool calls, reply with a short \
summary of your findings and do not call a tool."""

# Added to INVESTIGATE_REQUEST only when the retrieval tools are enabled (see Nodes.investigate).
RETRIEVAL_HINTS = {
    "search_past_fixes": "Start by calling search_past_fixes with the main failure message: a similar bug may "
                         "have been fixed before (treat it as a hint, not proof).",
    "lookup_docs": "Use lookup_docs for any tool message or failure pattern you are not sure about.",
    "probe_signals": "If a failure is only reported end to end (for example a transaction mismatch), use "
                     "list_signals and probe_signals to look at internal signals around the failing cycle "
                     "and find where the values first go wrong.",
    "query_design_graph": "To trace a wrong signal back to its source across modules, use query_design_graph "
                          "(drivers / fanout / users / describe); it gives the driving logic's file:line.",
}

STEP_LIMIT_NOTE = "Tool call budget used up; this call was not run. Summarize what you found."

DIAGNOSE_REQUEST = """\
Give your diagnosis as a single JSON object and nothing else:
{{
  "title": "about 10 words naming the defect in plain engineering language, e.g. FIFO reports full one entry early",
  "root_cause": "one or two sentences",
  "file": "path relative to the design folder, e.g. rtl/fifo.v",
  "line": <line number of the bug in the current file>,
  "category": "lint" | "logic" | "synth" | "flow",
  "evidence": ["log line or code fact", "..."],
  "confidence": "low" | "medium" | "high",
  "action": "fix" | "escalate",
  "escalation": null | "testbench_bug" | "flaky_test" | "ambiguous_spec"
}}
Categories: lint = the code does not lint or compile cleanly (syntax, undeclared names, widths); \
logic = it builds but behaves wrongly in simulation; synth = synthesis problem (latch, multiple \
drivers, combinational loop); flow = the RTL is fine but the build configuration in flow/ is wrong.
Use "high" only if the evidence clearly confirms the cause.
If the RTL is correct and the failure comes from somewhere you must not change, do not patch:
set "action" to "escalate" with "escalation" set to
  "testbench_bug"  (the testbench's expected value or checker is wrong; the RTL matches the spec),
  "flaky_test"     (the failure is not reproducible: it depends on a random seed or timing in the testbench),
  "ambiguous_spec" (the RTL and the test disagree on behavior the spec leaves undefined).
Otherwise use "action": "fix" and "escalation": null. An engineer will review escalations."""

JSON_REPAIR = """\
That reply was not valid: {error}. Reply with only the JSON object described above."""

FIX_REQUEST = """\
Now write the fix as a unified diff. Rules:
- Change only files under rtl/ or flow/. Never touch tb/ or design.yaml.
- Use headers "--- a/<path>" and "+++ b/<path>" and 3 lines of context.
- Output only the diff, in a ```diff block.

Current content of {file}:
```verilog
{content}
```"""

PATCH_RETRY = """\
The patch was rejected: {error}
Reply with a corrected unified diff only, in a ```diff block."""

ONESHOT_REQUEST = """\
Without using any tools, find the bug and fix it in one reply.

Check log excerpts:
{logs}

RTL files:
{files}

Reply with exactly two fenced blocks and nothing else:
1. A ```json block with the diagnosis:
   {{"root_cause": "...", "file": "rtl/...", "line": <int>, "category": "lint" | "logic" | "synth" | "flow",
     "evidence": ["..."], "confidence": "low" | "medium" | "high",
     "action": "fix" | "escalate", "escalation": null | "testbench_bug" | "flaky_test" | "ambiguous_spec"}}
   (lint = does not lint/compile cleanly; logic = wrong behavior in simulation; synth = latch,
   multiple drivers, or combinational loop; flow = build configuration in flow/ is wrong)
   If the RTL is correct and the failure comes from somewhere you must not change, do not patch:
   set "action" to "escalate" with "escalation" set to
     "testbench_bug"  (the testbench's expected value or checker is wrong; the RTL matches the spec),
     "flaky_test"     (the failure is not reproducible: it depends on a random seed or timing in the testbench),
     "ambiguous_spec" (the RTL and the test disagree on behavior the spec leaves undefined).
   Otherwise use "action": "fix" and "escalation": null. An engineer will review escalations.
2. Unless you escalate, a ```diff block with a unified diff that fixes it. Change only files under rtl/ or flow/, use headers
   "--- a/<path>" and "+++ b/<path>" and 3 lines of context."""

VERIFY_FAILED = """\
Your fix was applied on branch {branch}, but the checks still fail:
{checks}
The working copy has been reset to the original code. Investigate again, then diagnose and fix."""
