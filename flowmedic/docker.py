"""Run EDA tools inside this checkout's long-lived `flowmedic-tools-<hash>` Docker container.

The repo is mounted at /work in the container, so a repo-relative path `designs/fifo`
on the host is `/work/designs/fifo` inside the container.
"""
from __future__ import annotations

import hashlib
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from flowmedic.config import ROOT

def container_name(root: Path) -> str:
    """One tools container per checkout (flowmedic-tools-<8 hex of sha1(path)>), so two checkouts
    running checks at once never take the container from each other. The Makefile computes the same."""
    return "flowmedic-tools-" + hashlib.sha1(str(root).encode()).hexdigest()[:8]


CONTAINER = container_name(ROOT)
IMAGE = "flowmedic-tools:latest"
CONTAINER_ROOT = "/work"
DOCKER_NOT_RUNNING = "Docker is not running. Start Docker Desktop and retry."
TIMEOUT_EXIT_CODE = 124  # same code coreutils `timeout` uses


class DockerError(RuntimeError):
    """Docker is unavailable or the container could not be started."""


@dataclass(frozen=True)
class CmdResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_s: float

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


def _docker(args: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise DockerError("Docker CLI not found. Install Docker Desktop and retry.") from exc


def docker_running() -> bool:
    try:
        return _docker(["info", "--format", "{{.ServerVersion}}"], timeout=20).returncode == 0
    except (DockerError, subprocess.TimeoutExpired):
        return False


def container_running() -> bool:
    result = _docker(["inspect", "-f", "{{.State.Running}}", CONTAINER])
    return result.returncode == 0 and result.stdout.strip() == "true"


_verified = False      # this process already confirmed the container is mounted on ROOT


def mount_matches(source: str, root: Path) -> bool:
    """True if the container's /work mount source is this checkout (symlinks resolved)."""
    if not source:
        return False
    try:
        return Path(source).resolve() == Path(root).resolve()
    except OSError:
        return False


def _mount_source() -> str:
    """Host path mounted at /work in the running container ("" if none)."""
    fmt = '{{range .Mounts}}{{if eq .Destination "%s"}}{{.Source}}{{end}}{{end}}' % CONTAINER_ROOT
    result = _docker(["inspect", "-f", fmt, CONTAINER])
    return result.stdout.strip() if result.returncode == 0 else ""


def ensure_container() -> None:
    """Start the tools container if it isn't already running on this checkout. A container left
    running by another clone is recreated, so checks never run against someone else's files."""
    global _verified
    if _verified and container_running():
        return
    if not docker_running():
        raise DockerError(DOCKER_NOT_RUNNING)
    if container_running() and mount_matches(_mount_source(), ROOT):
        _verified = True                  # checked once per process; later calls skip the inspect
        return
    _verified = False
    _docker(["rm", "-f", CONTAINER])  # clear a stopped leftover, if any
    result = _docker([
        "run", "-d", "--name", CONTAINER,
        "-v", f"{ROOT}:{CONTAINER_ROOT}",
        "-w", CONTAINER_ROOT,
        IMAGE, "sleep", "infinity",
    ])
    if result.returncode != 0:
        raise DockerError(
            f"Could not start container {CONTAINER} (did `make setup` build {IMAGE}?): "
            f"{result.stderr.strip()}"
        )


def stop_container() -> None:
    _docker(["rm", "-f", CONTAINER])


def to_container_path(path: str | Path) -> str:
    """Translate a repo-relative (or absolute, inside the repo) host path to /work/..."""
    p = Path(path)
    if p.is_absolute():
        try:
            p = p.resolve().relative_to(ROOT)
        except ValueError as exc:
            raise ValueError(f"Path {path} is outside the repo {ROOT}") from exc
    if ".." in p.parts:
        raise ValueError(f"Path {path} must not contain '..'")
    rel = p.as_posix()
    return CONTAINER_ROOT if rel in ("", ".") else f"{CONTAINER_ROOT}/{rel}"


def run_in_container(cmd: list[str], cwd: str | Path = ".", timeout: int = 120) -> CmdResult:
    """Run `cmd` inside the container with working directory `cwd` (repo-relative).

    Never raises on a non-zero exit; a timeout returns exit code 124.
    """
    ensure_container()
    workdir = to_container_path(cwd)
    # `timeout` inside the container kills the tool; the host-side timeout is a backstop.
    full = ["exec", "-w", workdir, CONTAINER, "timeout", str(timeout), *cmd]
    start = time.monotonic()
    try:
        proc = _docker(full, timeout=timeout + 15)
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        return CmdResult(TIMEOUT_EXIT_CODE, out, f"Timed out after {timeout}s", float(timeout))
    duration = time.monotonic() - start
    stderr = proc.stderr
    if proc.returncode == TIMEOUT_EXIT_CODE:
        stderr += f"\nTimed out after {timeout}s"
    return CmdResult(proc.returncode, proc.stdout, stderr, round(duration, 3))


_VERSIONS: dict[str, str] | None = None


def tool_versions() -> dict[str, str]:
    """Versions of the EDA tools in the container (cached per process), recorded in every run."""
    global _VERSIONS
    if _VERSIONS is None:
        out = {}
        for name, cmd in (("verilator", ["verilator", "--version"]), ("iverilog", ["iverilog", "-V"]),
                          ("yosys", ["yosys", "-V"])):
            try:
                r = run_in_container(cmd, cwd=".", timeout=30)
                out[name] = (r.stdout + r.stderr).strip().splitlines()[0] if (r.stdout + r.stderr).strip() else "?"
            except Exception:  # noqa: BLE001 - versions are informational
                out[name] = "?"
        _VERSIONS = out
    return dict(_VERSIONS)
