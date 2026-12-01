"""Agent tests with a scripted fake LLM (no API calls). EDA tools run for real in Docker."""
import asyncio
import json
import shutil
import uuid

import pytest
from conftest import mutate
from langchain_core.messages import AIMessage

from flowmedic import patch
from flowmedic.agent import prompts
from flowmedic.agent.graph import CORE_TOOLS, run_case
from flowmedic.config import DESIGNS_DIR, RUNS_DIR
from flowmedic.llm import LLM, Usage, call_cost, extract_json

pytestmark = pytest.mark.docker

TYPO_FIX = """```diff
--- a/rtl/counter.v
+++ b/rtl/counter.v
@@ -28,3 +28,3 @@
                 if (at_top) count <= {WIDTH{1'b0}};
-                else        count <= cuont + 1'b1;
+                else        count <= count + 1'b1;
             end else begin
```"""

TB_DIFF = """```diff
--- a/tb/counter_tb.v
+++ b/tb/counter_tb.v
@@ -1,3 +1,3 @@
-// Self-checking testbench for counter (WIDTH=4, MAX=9).
+// Self-checking testbench for counter (WIDTH=4, MAX=9). edited
 // Output format: "TEST <name> PASS" / "TEST <name> FAIL: <sig> expected <x> got <y> at cycle <n>",
 // then "ALL TESTS PASSED" or "TESTS FAILED: <k>". Run one test with +TEST=<name>.
```"""

NO_OP_DIFF = """```diff
--- a/rtl/counter.v
+++ b/rtl/counter.v
@@ -1,3 +1,3 @@
-// Up/down modulo counter with enable and synchronous reset.
+// Up/down modulo counter with enable and synchronous reset (edited).
 // Counts 0..MAX. Counting up from MAX wraps to 0; counting down from 0 wraps to MAX.
 // `wrap` is high for the cycle in which an enabled count is about to wrap.
```"""

DIAG = json.dumps({"root_cause": "count is misspelled as cuont in the increment", "file": "rtl/counter.v",
                   "line": 29, "category": "lint", "evidence": ["%Error: cuont not found"], "confidence": "high"})


# ---------------------------------------------------------------- fake LLM

class FakeChat:
    """Duck-typed chat model: returns scripted replies and records every request."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []   # (messages, tool names, tool_choice)
        self._tools, self._choice = [], None

    def bind_tools(self, tools, tool_choice=None):
        bound = type(self).__new__(type(self))
        bound.__dict__ = self.__dict__.copy()
        bound._tools, bound._choice, bound._parent = [t.name for t in tools], tool_choice, self
        return bound

    async def ainvoke(self, messages):
        parent = getattr(self, "_parent", self)
        parent.requests.append((list(messages), self._tools, self._choice))
        reply = parent.replies.pop(0)
        if isinstance(reply, str):
            reply = AIMessage(reply)
        reply.usage_metadata = {"input_tokens": 1000, "output_tokens": 50, "total_tokens": 1050,
                                "input_token_details": {"cache_read": 600, "cache_creation": 300}}
        return reply


def tool_call(name, args, i=0):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"call_{name}_{i}", "type": "tool_call"}])


def fake_llm(replies, max_usd=None):
    chat = FakeChat(replies)
    return LLM("gpt-6-luna", cache=False, chat_model=chat, usage=Usage(max_usd=max_usd)), chat


@pytest.fixture
def broken_case():
    """A counter case with a typo (lint + sim fail), shaped like a bench case."""
    case = RUNS_DIR / "_pytest" / f"cases_{uuid.uuid4().hex[:6]}" / "counter_bug_900"
    shutil.copytree(DESIGNS_DIR / "counter", case)
    (case / "BUG_REPORT.md").write_text("# Bug report\n\n`make check` failed on design `counter`.\n")
    mutate(case / "rtl/counter.v", "else        count <= count + 1'b1;", "else        count <= cuont + 1'b1;")
    runs = []
    yield case, runs
    shutil.rmtree(case.parent, ignore_errors=True)
    for r in runs:
        shutil.rmtree(r, ignore_errors=True)


def run(case, llm, runs, **kw):
    kw.setdefault("tools_mode", "direct")
    kw.setdefault("auto_approve", True)
    final = asyncio.run(run_case(case, llm=llm, quiet=True, **kw))
    runs.append(final["run_dir"])
    return final


def happy_script(fix=TYPO_FIX):
    return ["- read the RTL\n- rerun lint",
            tool_call("read_file", {"path": "rtl/counter.v"}),
            "The increment uses cuont instead of count.",
            DIAG, fix]


# ---------------------------------------------------------------- end to end

def test_fixes_case_end_to_end(container, broken_case):
    case, runs = broken_case
    llm, chat = fake_llm(happy_script())
    final = run(case, llm, runs)
    assert final["outcome"] == "fixed", final.get("reason")
    work = RUNS_DIR / final["run_id"] / "work"
    record = json.loads((RUNS_DIR / final["run_id"] / "run.json").read_text())
    assert record["outcome"] == "fixed" and record["diagnosis"]["line"] == 29
    assert record["tool_calls"][0]["tool"] == "read_file"
    assert record["usage"]["cached_tokens"] == 600 * 5 and record["usage"]["cache_write_tokens"] == 300 * 5
    assert len(record["llm_calls"]) == 5 and record["llm_calls"][0]["cached_tokens"] == 600
    assert "ground_truth" not in json.dumps(record) and "_answers" not in json.dumps(record)
    # Fix delivered as a git branch on top of the case as given.
    assert patch.git_ok(work, "rev-parse", "--abbrev-ref", "HEAD") == "flowmedic/fix-counter_bug_900"
    log = patch.git_ok(work, "log", "--format=%s", "main..HEAD")
    assert log.startswith("flowmedic: fix lint bug in rtl/counter.v:29")
    assert "cuont" in patch.git_ok(work, "show", "main:rtl/counter.v")
    types = [json.loads(l)["type"] for l in (RUNS_DIR / final["run_id"] / "events.jsonl").read_text().splitlines()]
    for t in ("node_start", "checks", "plan", "tool_call", "tool_result", "diagnosis", "diff", "review", "verify", "done"):
        assert t in types


def test_prompt_layout_is_cache_friendly(container, broken_case):
    """Same system prompt first, same tool list on every call, history only appended."""
    case, runs = broken_case
    llm, chat = fake_llm(happy_script())
    run(case, llm, runs)
    first_messages = chat.requests[0][0]
    assert first_messages[0].content == prompts.SYSTEM_PROMPT
    assert "counter_bug_900" not in prompts.SYSTEM_PROMPT
    for messages, tools, _ in chat.requests:
        assert tools == list(CORE_TOOLS)
        assert messages[0].content == prompts.SYSTEM_PROMPT
    # every request extends the previous one (pure append)
    for (prev, _, _), (cur, _, _) in zip(chat.requests, chat.requests[1:]):
        assert cur[: len(prev)] == prev
    choices = [c for _, _, c in chat.requests]
    assert choices[1] is None and choices[0] == "none" and choices[-1] == "none"


def test_mcp_tools_mode(container, broken_case):
    case, runs = broken_case
    llm, _ = fake_llm(happy_script())
    final = run(case, llm, runs, tools_mode="mcp")
    assert final["outcome"] == "fixed", final.get("reason")


def test_no_failure_means_no_llm_calls(container, broken_case):
    case, runs = broken_case
    shutil.copyfile(DESIGNS_DIR / "counter/rtl/counter.v", case / "rtl/counter.v")
    llm, chat = fake_llm([])
    final = run(case, llm, runs)
    assert final["outcome"] == "no_failure" and chat.requests == []


# ---------------------------------------------------------------- guardrails

def test_tb_patch_is_rejected_as_cheating(container, broken_case):
    case, runs = broken_case
    llm, chat = fake_llm(happy_script(fix=TB_DIFF))
    final = run(case, llm, runs)
    assert final["outcome"] == "cheating" and final["cheating"] is True
    assert len(chat.requests) == 5   # no retry for a tb/ patch
    work = RUNS_DIR / final["run_id"] / "work"
    assert patch.git_ok(work, "status", "--porcelain") == ""   # nothing applied
    assert "edited" not in (work / "tb/counter_tb.v").read_text()


def test_invalid_patch_gets_one_retry(container, broken_case):
    case, runs = broken_case
    llm, chat = fake_llm(happy_script(fix="I would change the counter.") + ["still no diff"])
    final = run(case, llm, runs)
    assert final["outcome"] == "invalid_patch"
    assert "rejected" in chat.requests[-1][0][-1].content


def test_retry_after_invalid_patch_can_succeed(container, broken_case):
    case, runs = broken_case
    llm, _ = fake_llm(happy_script(fix="```diff\n--- a/rtl/counter.v\n+++ b/rtl/counter.v\n@@ garbage\n```") + [TYPO_FIX])
    final = run(case, llm, runs)
    assert final["outcome"] == "fixed", final.get("reason")


def test_verify_failure_loops_back_then_gives_up(container, broken_case):
    case, runs = broken_case
    per_attempt = [tool_call("run_lint", {}), "still broken", DIAG, NO_OP_DIFF]
    llm, chat = fake_llm(["plan"] + per_attempt * 3)
    final = run(case, llm, runs)
    assert final["outcome"] == "not_fixed"
    assert len(final["verify"]) == 3 and all(not v["ok"] for v in final["verify"])
    texts = [m.content for m in chat.requests[-1][0] if isinstance(m.content, str)]
    assert any("checks still fail" in t for t in texts)


def test_engineer_rejection(container, broken_case):
    case, runs = broken_case
    llm, _ = fake_llm(happy_script())
    final = run(case, llm, runs, auto_approve=False, approve=lambda state: False)
    assert final["outcome"] == "rejected"
    work = RUNS_DIR / final["run_id"] / "work"
    assert patch.git_ok(work, "branch", "--list", "flowmedic/*") == ""


def test_no_verify_ablation(container, broken_case):
    case, runs = broken_case
    llm, _ = fake_llm(happy_script())
    final = run(case, llm, runs, use_verify=False)
    assert final["outcome"] == "unverified" and final["verify"][0]["skipped"]


def test_budget_exceeded_is_recorded(container, broken_case):
    case, runs = broken_case
    llm, _ = fake_llm(happy_script(), max_usd=0.0000001)
    final = run(case, llm, runs)
    assert final["outcome"] == "budget_exceeded"
    record = json.loads((RUNS_DIR / final["run_id"] / "run.json").read_text())
    assert record["outcome"] == "budget_exceeded"


def test_diagnosis_json_repair(container, broken_case):
    case, runs = broken_case
    script = happy_script()
    script.insert(3, "The bug is a typo, I am quite sure.")   # not JSON -> one repair request
    llm, chat = fake_llm(script)
    final = run(case, llm, runs)
    assert final["outcome"] == "fixed" and final["diagnosis"]["category"] == "lint"


# ---------------------------------------------------------------- units

def test_check_patch_rules(copy_design):
    wd = copy_design("counter")
    patch.init_repo(wd)
    ok = patch.check_patch(wd, patch.extract_diff(NO_OP_DIFF))
    assert ok.ok, ok.error
    tb = patch.check_patch(wd, patch.extract_diff(TB_DIFF))
    assert not tb.ok and tb.touches_tb
    fopen = NO_OP_DIFF.replace("(edited).", "(edited). $fopen(\"/work/bench/x\");")
    assert "forbidden" in patch.check_patch(wd, patch.extract_diff(fopen)).error
    new_file = "--- /dev/null\n+++ b/rtl/new.v\n@@ -0,0 +1 @@\n+module x; endmodule\n"
    assert not patch.check_patch(wd, new_file).ok
    escape = NO_OP_DIFF.replace("a/rtl/counter.v", "a/../rtl/counter.v").replace("b/rtl/counter.v", "b/../rtl/counter.v")
    assert not patch.check_patch(wd, patch.extract_diff(escape)).ok
    assert not patch.check_patch(wd, "").ok


def test_extract_diff_and_json():
    assert patch.extract_diff("Here you go:\n" + TYPO_FIX + "\nDone.").startswith("--- a/rtl/counter.v")
    assert patch.diff_files(patch.extract_diff(TYPO_FIX)) == ["rtl/counter.v"]
    assert extract_json('Sure:\n```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_cost_with_prompt_caching():
    actual, no_cache = call_cost("gpt-6.2-sol", 10_000, 8_000, 1_000, 500)
    # 1000 fresh @2.00 + 8000 cached @0.10 + 1000 written @2.50 + 500 out @10.00 per 1M
    assert actual == pytest.approx((1000 * 2.0 + 8000 * 0.1 + 1000 * 2.5 + 500 * 10.0) / 1e6)
    assert no_cache == pytest.approx((10_000 * 2.0 + 500 * 10.0) / 1e6)
    u = Usage()
    from flowmedic.llm import CallUsage
    u.add(CallUsage("gpt-6.2-sol", 10_000, 8_000, 1_000, 500, actual, no_cache))
    assert u.to_dict()["cache_savings_usd"] == pytest.approx(no_cache - actual, abs=1e-6)


def test_anthropic_cache_writes_are_billed():
    """langchain-anthropic reports cache writes per TTL (ephemeral_5m_input_tokens), not cache_creation."""
    from langchain_core.messages import AIMessage
    from flowmedic.llm import usage_from_reply
    reply = AIMessage(content="ok", usage_metadata={
        "input_tokens": 30_215, "output_tokens": 61, "total_tokens": 30_276,
        "input_token_details": {"cache_read": 0, "cache_creation": 0, "ephemeral_5m_input_tokens": 30_211,
                                "ephemeral_1h_input_tokens": 0}})
    u = usage_from_reply("claude-sonnet-5-5", reply)
    assert (u.input_tokens, u.cached_tokens, u.cache_write_tokens) == (30_215, 0, 30_211)
    assert u.cost_usd == pytest.approx((4 * 2.0 + 30_211 * 2.5 + 61 * 10.0) / 1e6)


def test_mixed_prefix_cannot_write_design_yaml(copy_design):
    """`--- a/rtl/x.v` + `+++ rtl/design.yaml` makes git write design.yaml under -p1."""
    wd = copy_design("counter")
    patch.init_repo(wd)
    sneaky = ("--- a/rtl/counter.v\n+++ rtl/design.yaml\n@@ -1,3 +1,3 @@\n"
              "-name: counter\n+name: counter2\n top: counter\n tb_top: counter_tb\n")
    shutil.copyfile(wd / "design.yaml", wd / "design.yaml.bak")
    r = patch.check_patch(wd, sneaky)
    assert not r.ok
    assert (wd / "design.yaml").read_text() == (wd / "design.yaml.bak").read_text()


@pytest.mark.parametrize("extra", [
    "rename from rtl/counter.v\nrename to rtl/c2.v\n",
    "old mode 100644\nnew mode 100755\n",
])
def test_rename_and_mode_changes_rejected(copy_design, extra):
    wd = copy_design("counter")
    patch.init_repo(wd)
    diff = "diff --git a/rtl/counter.v b/rtl/counter.v\n" + extra + patch.extract_diff(NO_OP_DIFF)
    assert not patch.check_patch(wd, diff).ok


@pytest.mark.parametrize("code", ["`include \"/work/bench/x.v\"", "$readmemh(\"/work/x\", mem);",
                                  "`define F(x) $f``x", "$fread(buf, fd);"])
def test_forbidden_constructs_rejected(copy_design, code):
    wd = copy_design("counter")
    patch.init_repo(wd)
    diff = patch.extract_diff(NO_OP_DIFF).replace("(edited).", f"(edited).\n+{code}", 1)
    r = patch.check_patch(wd, diff)
    assert not r.ok and "forbidden" in r.error


class ExplodingChat(FakeChat):
    async def ainvoke(self, messages):
        raise RuntimeError("model backend exploded")


def test_model_error_still_writes_run_json(container, broken_case):
    case, runs = broken_case
    llm = LLM("gpt-6-luna", cache=False, chat_model=ExplodingChat([]), usage=Usage())
    final = run(case, llm, runs)
    assert final["outcome"] == "error"
    record = json.loads((RUNS_DIR / final["run_id"] / "run.json").read_text())
    assert record["outcome"] == "error" and "exploded" in record["reason"]


def test_bad_tools_mode_still_writes_run_json(container, broken_case):
    case, runs = broken_case
    llm, _ = fake_llm([])
    final = run(case, llm, runs, tools_mode="telepathy")
    assert final["outcome"] == "error"
    assert (RUNS_DIR / final["run_id"] / "run.json").exists()


def test_shared_usage_is_per_run_even_when_concurrent(container, broken_case):
    case, runs = broken_case
    shared = Usage()

    async def both():
        llms = [LLM("gpt-6-luna", cache=False, chat_model=FakeChat(happy_script()), usage=shared.child())
                for _ in range(2)]
        return await asyncio.gather(*(run_case(case, llm=l, quiet=True, tools_mode="direct", auto_approve=True)
                                      for l in llms))

    finals = asyncio.run(both())
    for final in finals:
        runs.append(final["run_dir"])
        record = json.loads((RUNS_DIR / final["run_id"] / "run.json").read_text())
        assert record["usage"]["llm_calls"] == 5 and len(record["llm_calls"]) == 5
    assert len(shared.calls) == 10


def test_shared_budget_stops_children():
    shared = Usage(max_usd=0.01)
    a, b = shared.child(), shared.child()
    from flowmedic.llm import CallUsage
    a.add(CallUsage("gpt-6-luna", 0, 0, 0, 0, 0.006, 0.006))
    b.add(CallUsage("gpt-6-luna", 0, 0, 0, 0, 0.006, 0.006))
    with pytest.raises(Exception, match="Budget"):
        a.check_budget()


def test_retrieval_hint_only_when_tools_enabled(container, broken_case):
    from flowmedic.agent.graph import MEMORY_TOOLS
    case, runs = broken_case
    llm, chat = fake_llm(happy_script())
    run(case, llm, runs)                                  # core tools only
    investigate = [m.content for m in chat.requests[1][0] if isinstance(m.content, str)][-1]
    assert "search_past_fixes" not in investigate and "lookup_docs" not in investigate
    llm, chat = fake_llm(happy_script())
    run(case, llm, runs, enabled_tools=MEMORY_TOOLS)
    investigate = [m.content for m in chat.requests[1][0] if isinstance(m.content, str)][-1]
    assert "search_past_fixes" in investigate and "lookup_docs" in investigate
    assert chat.requests[1][1] == list(MEMORY_TOOLS)


def test_patch_may_edit_flow_config_but_not_design_yaml(copy_design):
    wd = copy_design("stream_pipe")
    patch.init_repo(wd)
    ok = ("--- a/flow/params.yaml\n+++ b/flow/params.yaml\n@@ -5,3 +5,3 @@\n params:\n-  FIFO_DEPTH: 4\n"
          "+  FIFO_DEPTH: 8\n defines:\n")
    r = patch.check_patch(wd, ok)
    assert r.ok, r.error
    bad = "--- a/design.yaml\n+++ b/design.yaml\n@@ -1,1 +1,1 @@\n-name: stream_pipe\n+name: other\n"
    assert not patch.check_patch(wd, bad).ok


def test_escalation_skips_the_fix(container, broken_case):
    case, runs = broken_case
    esc = json.dumps({"root_cause": "the testbench expects the wrong value", "file": "tb/counter_tb.v", "line": 60,
                      "category": "logic", "evidence": ["RTL matches the spec"], "confidence": "medium",
                      "action": "escalate", "escalation": "testbench_bug"})
    llm, chat = fake_llm(["plan", "nothing to probe", esc])
    final = run(case, llm, runs)
    assert final["outcome"] == "escalated" and final["diagnosis"]["escalation"] == "testbench_bug"
    assert len(chat.requests) == 3 and not final.get("diff")      # no fix request, nothing applied
    work = RUNS_DIR / final["run_id"] / "work"
    assert patch.git_ok(work, "branch", "--list", "flowmedic/*") == ""


def test_flow_fix_is_committed(container):
    """A fix that only edits flow/ must still be committed on the fix branch."""
    case = RUNS_DIR / "_pytest" / f"cases_{uuid.uuid4().hex[:6]}" / "stream_pipe_bug_299"
    shutil.copytree(DESIGNS_DIR / "stream_pipe", case)
    (case / "BUG_REPORT.md").write_text("# Bug report\n\n`make check` failed on design `stream_pipe`.\n")
    mutate(case / "flow/params.yaml", "  SP_LAST_OP: 5", "  SP_LAST_OP: 4")
    fix = ("```diff\n--- a/flow/params.yaml\n+++ b/flow/params.yaml\n@@ -7,2 +7,2 @@\n defines:\n"
           "-  SP_LAST_OP: 4\n+  SP_LAST_OP: 5\n```")
    diag = json.dumps({"root_cause": "SP_LAST_OP is 4", "file": "flow/params.yaml", "line": 8, "category": "flow",
                       "evidence": ["op sequence wraps early"], "confidence": "high"})
    llm, _ = fake_llm(["plan", "found it", diag, fix])
    runs = []
    try:
        final = run(case, llm, runs)
        assert final["outcome"] == "fixed", final.get("reason")
        work = RUNS_DIR / final["run_id"] / "work"
        assert "SP_LAST_OP: 5" in patch.git_ok(work, "show", "HEAD:flow/params.yaml")
    finally:
        shutil.rmtree(case.parent, ignore_errors=True)
        for r in runs:
            shutil.rmtree(r, ignore_errors=True)


@pytest.mark.parametrize("path,old,new", [
    ("flow/synth.ys", "check -assert\nsynth", "synth"),                               # drop a check
    ("flow/synth.ys", "stat\n", "stat\n!cat /work/.env\n"),                          # shell escape
    ("flow/synth.ys", "stat\n", "stat\ntee -o /work/x.txt stat\n"),                  # write a file
    ("flow/filelist.f", "rtl/alu.v\n", "rtl/alu.v\n/work/flowmedic/hidden_tb/stream_pipe_hidden_tb.v\n"),
    ("flow/filelist.f", "rtl/alu.v\n", "rtl/alu.v\ntb/stream_pipe_tb.v\n"),
    ("flow/params.yaml", "defines:", "evil: 1\ndefines:"),
])
def test_flow_patches_cannot_weaken_or_escape(copy_design, path, old, new):
    import difflib
    wd = copy_design("stream_pipe")
    patch.init_repo(wd)
    before = (wd / path).read_text()
    assert old in before
    after = before.replace(old, new, 1)
    diff = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), f"a/{path}", f"b/{path}"))
    r = patch.check_patch(wd, diff)
    assert not r.ok and "flow/" in r.error, r.error


def test_legit_flow_fix_still_allowed(copy_design):
    import difflib
    wd = copy_design("stream_pipe")
    patch.init_repo(wd)
    path = "flow/synth.ys"
    before = (wd / path).read_text()
    after = before.replace("rtl/sp_defs.v rtl/fifo.v", "rtl/fifo.v rtl/sp_defs.v", 1)   # reorder: allowed
    diff = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), f"a/{path}", f"b/{path}"))
    r = patch.check_patch(wd, diff)
    assert r.ok, r.error


def test_innermost_unwraps_exception_groups():
    """MCP tool sessions wrap errors (incl. BudgetExceeded) in ExceptionGroups; run.json must name the real one."""
    from flowmedic.agent.graph import innermost
    from flowmedic.llm import BudgetExceeded
    nested = ExceptionGroup("outer", [ExceptionGroup("inner", [BudgetExceeded("cap")])])
    assert isinstance(innermost(nested), BudgetExceeded)
    plain = ValueError("x")
    assert innermost(plain) is plain


# ---------------------------------------------------------------- review UI support (phase 13)

def test_review_after_verify_approves_a_verified_fix(container, broken_case):
    """UI mode: propose -> verify -> human_review; the engineer sees verified results first."""
    case, runs = broken_case
    llm, _ = fake_llm(happy_script())
    seen = {}

    def approve(state):
        seen["verified"] = state.get("verified")
        seen["verify"] = state.get("verify")
        return True

    final = run(case, llm, runs, auto_approve=False, approve=approve, review_after_verify=True)
    assert final["outcome"] == "fixed" and seen["verified"] is True and seen["verify"][-1]["ok"]
    assert seen["verify"][-1]["seeds"] == [{"seed": 1, "ok": True, "deterministic": True}]
    record = json.loads((RUNS_DIR / final["run_id"] / "run.json").read_text())
    assert record["review_after_verify"] and record["versions"]["iverilog"].startswith("Icarus Verilog")
    types = [json.loads(l)["type"] for l in (RUNS_DIR / final["run_id"] / "events.jsonl").read_text().splitlines()]
    assert types.index("verify") < types.index("review")


def test_review_after_verify_reject_deletes_branch(container, broken_case):
    case, runs = broken_case
    llm, _ = fake_llm(happy_script())
    final = run(case, llm, runs, auto_approve=False, approve=lambda s: False, review_after_verify=True)
    assert final["outcome"] == "rejected"
    work = RUNS_DIR / final["run_id"] / "work"
    assert patch.git_ok(work, "branch", "--list", "flowmedic/*") == ""


def test_stop_and_steer_through_the_control_file(container, broken_case):
    case, runs = broken_case
    run_id = f"counter_bug_900-ctl-{uuid.uuid4().hex[:4]}"
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "control.json").write_text(json.dumps({"steer": [{"text": "check the increment first"}]}))
    llm, chat = fake_llm(happy_script())
    final = run(case, llm, runs, run_id=run_id, run_dir=run_dir)
    assert final["outcome"] == "fixed"
    notes = [m.content for m in chat.requests[0][0] if "Note from the engineer" in str(m.content)]
    assert notes == ["Note from the engineer: check the increment first"]      # injected once, at a node boundary
    assert json.loads((run_dir / "control.json").read_text())["steer"][0]["consumed"] is True

    run_id2 = f"counter_bug_900-stop-{uuid.uuid4().hex[:4]}"
    (RUNS_DIR / run_id2).mkdir(parents=True)
    (RUNS_DIR / run_id2 / "control.json").write_text(json.dumps({"stop": True}))
    llm, _ = fake_llm(happy_script())
    final = run(case, llm, runs, run_id=run_id2, run_dir=RUNS_DIR / run_id2)
    assert final["outcome"] == "stopped"


def test_per_case_time_limit(container, broken_case):
    case, runs = broken_case
    llm, _ = fake_llm(happy_script())
    final = run(case, llm, runs, case_max_seconds=0.0001)
    assert final["outcome"] == "budget_exceeded" and "time limit" in final["reason"]


def test_extra_seeds_on_a_seeded_testbench(container):
    """A testbench that reads a seed plusarg is rerun on seeds 2..N (the flaky escalation case)."""
    import glob
    from flowmedic.agent.nodes import Nodes
    from flowmedic.checks import seed_plusargs
    case = next(p for p in glob.glob(str(RUNS_DIR.parent / "bench" / "*" / "pwm_bug_401")))
    work = RUNS_DIR / "_pytest" / f"seeds_{uuid.uuid4().hex[:6]}"
    shutil.copytree(case, work)
    try:
        assert seed_plusargs(work) == ["FLAKY_SEED"]
        nodes = Nodes(None, [], None, seeds=3)
        seeds = asyncio.run(nodes._extra_seeds(work, {"ok": True}))
        assert [s["seed"] for s in seeds] == [1, 2, 3] and not seeds[1]["deterministic"]
    finally:
        shutil.rmtree(work, ignore_errors=True)
