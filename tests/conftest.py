"""Shared pytest fixtures."""
import shutil
import uuid

import pytest

from flowmedic.config import DESIGNS_DIR, RUNS_DIR
from flowmedic.docker import DockerError, ensure_container


@pytest.fixture(scope="session")
def container():
    """Make sure the tools container is up; tests that need EDA tools use this fixture."""
    try:
        ensure_container()
    except DockerError as exc:
        pytest.fail(str(exc))


@pytest.fixture
def copy_design():
    """Copy a design to runs/_pytest/<id>/work (inside the container mount, shaped like a
    real run's working copy) and delete it afterwards."""
    made = []

    def _copy(name):
        run_dir = RUNS_DIR / "_pytest" / f"{name}_{uuid.uuid4().hex[:8]}"
        shutil.copytree(DESIGNS_DIR / name, run_dir / "work")
        made.append(run_dir)
        return run_dir / "work"

    yield _copy
    for d in made:
        shutil.rmtree(d, ignore_errors=True)


def mutate(path, old, new):
    """Replace the first `old` with `new` in a file (fails if `old` isn't there)."""
    text = path.read_text()
    assert old in text, f"mutation anchor not found: {old!r}"
    path.write_text(text.replace(old, new, 1))
