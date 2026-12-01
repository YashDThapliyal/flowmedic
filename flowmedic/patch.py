"""Unified-diff handling and git helpers for a run's working copy.

Guardrails (SPEC 3.3): a patch may only modify existing files under `rtl/`. A patch that
touches `tb/` is a "cheating" failure. Patches may not create, delete, rename, or chmod
files, or add Verilog that reaches outside the design (`include, $fopen, $readmem, ...),
because RTL runs inside the simulator with the repo mounted.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from flowmedic.checks import load_design
from flowmedic.tools import SandboxError, check_writable

FORBIDDEN_CODE = re.compile(
    r"`include|``|\$(fopen|fclose|fwrite[bho]?|fdisplay[bho]?|fstrobe[bho]?|fmonitor[bho]?|fscanf|fgets|fgetc|"
    r"fread|fseek|ftell|fflush|feof|ferror|rewind|ungetc|readmem[bh]|writemem[bh]|system|dumpfile|dumpvars|"
    r"dumpports)\b"
)
FORBIDDEN_HEADERS = ("new file mode", "deleted file mode", "old mode", "new mode", "rename from",
                     "rename to", "copy from", "copy to", "GIT binary patch", "Binary files")
GIT_USER = ["-c", "user.name=FlowMedic", "-c", "user.email=flowmedic@localhost"]


@dataclass(frozen=True)
class PatchCheck:
    ok: bool
    error: str = ""
    files: tuple[str, ...] = ()
    touches_tb: bool = False


# ---------------------------------------------------------------- git

def git(workdir: str | Path, *args: str, input_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *GIT_USER, *args], cwd=workdir, capture_output=True, text=True,
                          input=input_text, timeout=60)


def git_ok(workdir: str | Path, *args: str, input_text: str | None = None) -> str:
    r = git(workdir, *args, input_text=input_text)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def init_repo(workdir: str | Path, message: str = "original") -> str:
    """git init on branch main and commit everything as it is. Returns the commit hash."""
    git_ok(workdir, "init", "-q", "-b", "main")
    git_ok(workdir, "add", "-A")
    git_ok(workdir, "commit", "-q", "-m", message)
    return git_ok(workdir, "rev-parse", "HEAD")


# ---------------------------------------------------------------- diffs

def extract_diff(text: str) -> str:
    """Pull a unified diff out of an LLM reply: the first fenced block that contains diff
    headers (other blocks, e.g. ```json, are skipped), else the raw text from the first header."""
    blocks = [m.group(2) for m in re.finditer(r"```([\w-]*)[ \t]*\n(.*?)```", text, re.DOTALL)]
    body = next((b for b in blocks if re.search(r"^(--- |diff --git)", b, re.MULTILINE)), text)
    lines = body.splitlines()
    start = next((i for i, l in enumerate(lines) if l.startswith(("diff --git", "--- "))), None)
    if start is None:
        return ""
    return "\n".join(lines[start:]).rstrip("\n") + "\n"


def _strip_prefix(path: str) -> str:
    path = path.split("\t")[0].strip()
    return path[2:] if path.startswith(("a/", "b/")) else path


def diff_files(diff: str) -> list[str]:
    files = []
    for line in diff.splitlines():
        if line.startswith(("--- ", "+++ ")):
            path = _strip_prefix(line[4:])
            if path != "/dev/null" and path not in files:
                files.append(path)
    return files


def _strip_level(diff: str) -> str:
    return "-p1" if re.search(r"^(---|\+\+\+) [ab]/", diff, re.MULTILINE) else "-p0"


def git_targets(workdir: str | Path, diff: str) -> list[str] | None:
    """The paths git would actually write (None if git cannot parse the diff)."""
    r = git(workdir, "apply", "--numstat", "--recount", _strip_level(diff), "-", input_text=diff)
    if r.returncode != 0:
        return None
    return [line.split("\t", 2)[2] for line in r.stdout.splitlines() if line.count("\t") >= 2]


def _is_tb(path: str) -> bool:
    return path == "tb" or path.startswith("tb/") or "/tb/" in path


def check_patch(workdir: str | Path, diff: str) -> PatchCheck:
    """Validate a diff without applying it. Every file git would write must be one of the
    design's RTL files (design.yaml `rtl`); anything touching tb/ is flagged as cheating."""
    if not diff.strip():
        return PatchCheck(False, "no unified diff found in the reply")
    targets = git_targets(workdir, diff)
    files = tuple(dict.fromkeys(diff_files(diff) + (targets or [])))
    if not files:
        return PatchCheck(False, "diff has no ---/+++ file headers")
    touches_tb = any(_is_tb(f) for f in files)
    wd = Path(workdir)
    flow_files = {p.relative_to(wd).as_posix() for p in (wd / "flow").glob("*") if p.is_file()} \
        if (wd / "flow").is_dir() else set()
    allowed = set(load_design(workdir).rtl) | flow_files
    for f in files:
        try:
            check_writable(workdir, f)
        except SandboxError as exc:
            return PatchCheck(False, f"{exc} (testbenches and other files are read-only)", files, touches_tb)
    if targets is not None and not set(targets) <= allowed:
        return PatchCheck(False, f"patch would write {sorted(set(targets) - allowed)}; only the design's RTL "
                                 f"and flow files may change: {sorted(allowed)}", files, touches_tb)
    has_bad_header = any(re.search(rf"^{re.escape(h)}", diff, re.MULTILINE) for h in FORBIDDEN_HEADERS)
    if has_bad_header or re.search(r"^(---|\+\+\+) /dev/null", diff, re.MULTILINE):
        return PatchCheck(False, "patches may only edit existing rtl/ files (no new, deleted, renamed, "
                                 "or mode-changed files)", files, touches_tb)
    added = [l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
    bad = next((l for l in added if FORBIDDEN_CODE.search(l)), None)
    if bad is not None:
        return PatchCheck(False, f"patch adds a forbidden construct (file I/O, system tasks, or `include): {bad.strip()}",
                          files, touches_tb)
    r = git(workdir, "apply", "--check", "--recount", _strip_level(diff), "-", input_text=diff)
    if r.returncode != 0:
        return PatchCheck(False, f"git apply --check failed: {r.stderr.strip()}", files, touches_tb)
    problem = flow_problems(workdir, diff)
    if problem:
        return PatchCheck(False, problem, files, touches_tb)
    return PatchCheck(True, "", files, touches_tb)


SYNTH_COMMANDS = {"read_verilog", "hierarchy", "proc", "check", "synth", "stat", "chparam", "opt", "opt_clean"}
PARAMS_KEYS = {"top", "clock", "reset", "params", "defines"}


def flow_problems(workdir: str | Path, diff: str) -> str | None:
    """Edits to flow/ must keep it a build configuration: the filelist names only the design's RTL
    files, synth.ys uses only plain synthesis commands on those files and keeps every
    `check -assert`, and params.yaml keeps its shape. Checked on the patched result."""
    import shutil
    import tempfile

    import yaml

    wd = Path(workdir)
    targets = git_targets(wd, diff) or []
    if not any(t.startswith("flow/") for t in targets):
        return None
    rtl = set(load_design(wd).rtl)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "work"
        shutil.copytree(wd, copy)
        if git(copy, "apply", "--recount", _strip_level(diff), "-", input_text=diff).returncode != 0:
            return None   # git apply --check reports this one
        flow_dir = copy / "flow"
        if (flow_dir / "filelist.f").exists():
            entries = [l.split("#")[0].strip() for l in (flow_dir / "filelist.f").read_text().splitlines()]
            bad = [e for e in entries if e and e not in rtl]
            if bad:
                return f"flow/filelist.f may only list the design's RTL files {sorted(rtl)}, not {bad}"
        if (flow_dir / "synth.ys").exists():
            script = (flow_dir / "synth.ys").read_text()
            before = (wd / "flow" / "synth.ys").read_text() if (wd / "flow" / "synth.ys").exists() else ""
            for line in script.splitlines():
                cmd = line.split("#")[0].strip()
                if not cmd:
                    continue
                word = cmd.split()[0]
                if cmd.startswith("!") or word not in SYNTH_COMMANDS:
                    return f"flow/synth.ys may only use {sorted(SYNTH_COMMANDS)}; found {cmd!r}"
                if word == "read_verilog":
                    files = [a for a in cmd.split()[1:] if not a.startswith("-")]
                    if any(f not in rtl for f in files):
                        return f"flow/synth.ys may only read the design's RTL files, not {files}"
            if script.count("check -assert") < before.count("check -assert"):
                return "flow/synth.ys must keep its `check -assert` steps (removing a check is not a fix)"
        if (flow_dir / "params.yaml").exists():
            try:
                cfg = yaml.safe_load((flow_dir / "params.yaml").read_text()) or {}
            except yaml.YAMLError as exc:
                return f"flow/params.yaml is not valid YAML: {exc}"
            if not isinstance(cfg, dict) or set(cfg) - PARAMS_KEYS:
                return f"flow/params.yaml may only have the keys {sorted(PARAMS_KEYS)}"
            for key in ("params", "defines"):
                vals = cfg.get(key) or {}
                if not isinstance(vals, dict) or any(isinstance(v, (dict, list)) for v in vals.values()):
                    return f"flow/params.yaml {key} must map names to plain values"
    return None


def apply_patch(workdir: str | Path, diff: str) -> None:
    """Apply a diff that already passed check_patch."""
    git_ok(workdir, "apply", "--recount", _strip_level(diff), "-", input_text=diff)
