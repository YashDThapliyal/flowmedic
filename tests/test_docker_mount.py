"""The tools container must be mounted on *this* checkout, or a second clone would silently run
its checks against another repo's files."""
from pathlib import Path

from flowmedic.docker import mount_matches


def test_same_checkout_matches(tmp_path: Path):
    assert mount_matches(str(tmp_path), tmp_path)


def test_other_checkout_does_not_match(tmp_path: Path):
    other = tmp_path / "other"
    other.mkdir()
    assert not mount_matches(str(other), tmp_path)


def test_missing_mount_does_not_match(tmp_path: Path):
    assert not mount_matches("", tmp_path)


def test_symlinked_paths_match(tmp_path: Path):
    link = tmp_path.parent / f"{tmp_path.name}-link"
    link.symlink_to(tmp_path)
    try:
        assert mount_matches(str(link), tmp_path)
    finally:
        link.unlink()


def test_each_checkout_gets_its_own_container_name(tmp_path: Path):
    """Two checkouts (or the stop hook's `make test` next to a fresh-clone check) must never share
    one container: they would recreate it under each other's running tools."""
    from flowmedic.docker import container_name
    a, b = tmp_path / "a", tmp_path / "b"
    assert container_name(a) != container_name(b)
    assert container_name(a) == container_name(a)
    assert container_name(a).startswith("flowmedic-tools-")


def test_makefile_computes_the_same_name():
    import hashlib
    import re
    from flowmedic.config import ROOT
    from flowmedic.docker import CONTAINER
    make = (ROOT / "Makefile").read_text()
    assert re.search(r"^CONTAINER := flowmedic-tools-\$\(shell .*shasum", make, re.M)
    assert CONTAINER == "flowmedic-tools-" + hashlib.sha1(str(ROOT).encode()).hexdigest()[:8]
