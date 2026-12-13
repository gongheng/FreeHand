"""Stale index.lock files in the snapshot repository are cleaned up and do not permanently disable /undo."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from freehand import snapshots
from freehand.snapshots import SnapshotError, Snapshots


def _setup(tmp_path: Path) -> tuple[Path, Snapshots]:
    work = tmp_path / "work"
    sess = tmp_path / "session"
    work.mkdir()
    sess.mkdir()
    (work / "a.txt").write_text("v1\n")
    return work, Snapshots(sess, work)


def test_stale_index_lock_is_cleaned_before_checkpoint(tmp_path):
    work, snaps = _setup(tmp_path)
    assert snaps.checkpoint("first")

    (snaps.git_dir / "index.lock").write_text("")
    other_ref_lock = snaps.git_dir / "refs" / "heads" / "gc-other.lock"
    other_ref_lock.parent.mkdir(parents=True, exist_ok=True)
    other_ref_lock.write_text("")

    (work / "a.txt").write_text("v2\n")
    commit = snaps.checkpoint("second")
    assert commit and snaps.disabled is None
    assert not (snaps.git_dir / "index.lock").exists()
    assert other_ref_lock.exists()

    (work / "a.txt").write_text("v3\n")
    snaps.undo()
    assert (work / "a.txt").read_text() == "v2\n"


def test_index_lock_is_not_removed_when_flock_is_not_held(tmp_path, monkeypatch):
    fcntl = pytest.importorskip("fcntl")

    _, snaps = _setup(tmp_path)
    assert snaps.checkpoint("first")
    lock = snaps.git_dir / "index.lock"
    lock.write_text("")

    def fail_flock(*args, **kwargs):
        raise OSError("locking unavailable")

    monkeypatch.setattr(fcntl, "flock", fail_flock)
    with snaps._locked():
        assert lock.exists()
    assert lock.exists()


def test_stale_index_lock_is_cleaned_before_diff_and_undo(tmp_path):
    work, snaps = _setup(tmp_path)
    commit = snaps.checkpoint("first")
    assert commit

    (work / "a.txt").write_text("v2\n")
    (snaps.git_dir / "index.lock").write_text("")

    diff = snaps.diff(commit)
    assert [f["path"] for f in diff["files"]] == ["a.txt"]
    assert not (snaps.git_dir / "index.lock").exists()

    (snaps.git_dir / "index.lock").write_text("")
    snaps.undo()
    assert (work / "a.txt").read_text() == "v1\n"
    assert not (snaps.git_dir / "index.lock").exists()


def test_timeout_cleans_up_lock_and_recovers_on_next_checkpoint(tmp_path, monkeypatch):
    work, snaps = _setup(tmp_path)
    assert snaps.checkpoint("initial")

    real_run = subprocess.run
    timed_out = {"done": False}

    def flaky_run(cmd, *args, **kwargs):
        if not timed_out["done"] and "add" in cmd:
            timed_out["done"] = True
            (snaps.git_dir / "index.lock").write_text("")
            raise subprocess.TimeoutExpired(cmd, snapshots.TIMEOUT_S)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(snapshots.subprocess, "run", flaky_run)
    (work / "a.txt").write_text("v2\n")
    assert snaps.checkpoint("timed out") is None
    assert snaps.disabled and "until the next checkpoint succeeds" in snaps.disabled
    assert not (snaps.git_dir / "index.lock").exists()

    (work / "a.txt").write_text("v3\n")
    commit = snaps.checkpoint("recovered")
    assert commit and snaps.disabled is None

    (work / "a.txt").write_text("v4\n")
    snaps.undo()
    assert (work / "a.txt").read_text() == "v3\n"


def test_repeated_timeouts_disable_snapshots_permanently(tmp_path, monkeypatch):
    _, snaps = _setup(tmp_path)
    assert snaps.checkpoint("initial")

    calls = {"count": 0}
    real_run = subprocess.run

    def always_timeout(cmd, *args, **kwargs):
        if "add" in cmd:
            calls["count"] += 1
            raise subprocess.TimeoutExpired(cmd, snapshots.TIMEOUT_S)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(snapshots.subprocess, "run", always_timeout)
    assert snaps.checkpoint("slow 1") is None
    assert snaps.disabled and "until the next checkpoint succeeds" in snaps.disabled
    assert snaps.checkpoint("slow 2") is None
    assert snaps.disabled and "for this session" in snaps.disabled
    assert calls["count"] == 2
    assert snaps.checkpoint("slow 3") is None
    assert calls["count"] == 2


def test_transient_error_clears_disabled_once_resolved(tmp_path, monkeypatch):
    _, snaps = _setup(tmp_path)
    real_commit = snaps._commit
    fail_once = {"fail": True}

    def flaky_commit(message: str) -> str:
        if fail_once["fail"]:
            fail_once["fail"] = False
            raise SnapshotError("temporary failure")
        return real_commit(message)

    monkeypatch.setattr(snaps, "_commit", flaky_commit)
    assert snaps.checkpoint("first") is None
    assert snaps.disabled and "until the next checkpoint succeeds" in snaps.disabled

    commit = snaps.checkpoint("second")
    assert commit and snaps.disabled is None

    home_snaps = Snapshots(tmp_path / "home-sess", Path.home())
    assert home_snaps.disabled and home_snaps.checkpoint("nope") is None
    assert home_snaps.disabled is not None
