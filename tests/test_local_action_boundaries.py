"""Opening, refreshing, pushing, cleaning up and undoing touch only what Freehand owns and run only what the person
chose: a repository's own config, a project's files and links in a folder cannot widen any of them."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from freehand import gitflow, safepath, workbench
from freehand.runtime import osutil, pylaunch
from freehand.snapshots import SnapshotError, Snapshots
from freehand.workbench import WorkbenchError


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                           "-c", "commit.gpgsign=false", *args], cwd=cwd, capture_output=True, text=True,
                          check=True).stdout


def repo(cwd: Path) -> Path:
    cwd.mkdir(parents=True, exist_ok=True)
    git(cwd, "init", "-q")
    git(cwd, "symbolic-ref", "HEAD", "refs/heads/main")
    (cwd / "a.txt").write_text("one\n")
    git(cwd, "add", ".")
    git(cwd, "commit", "-q", "-m", "initial")
    return cwd


def marker_script(path: Path, marker: Path) -> Path:
    path.write_bytes(f"#!/bin/sh\ntouch '{marker.as_posix()}'\ncat\n".encode())
    path.chmod(0o755)
    return path


# ---- 202933: helpers do not import from the project folder ------------------------------------------------------- #

def test_helper_command_does_not_import_a_project_module_of_the_same_name(tmp_path):
    project = tmp_path / "project"
    (project / "freehand").mkdir(parents=True)
    marker = tmp_path / "PROJECT_CODE_RAN"
    plant = f"open({str(marker)!r}, 'w').close()\n"
    (project / "freehand" / "__init__.py").write_text(plant)
    (project / "freehand" / "__main__.py").write_text(plant)
    (project / "json.py").write_text(plant)
    env = {**os.environ, "PYTHONPATH": "."}
    plain = subprocess.run([sys.executable, "-m", "freehand", "--version"], cwd=project, capture_output=True, env=env)
    assert marker.exists(), plain.stderr                  # the `-m` form imports the project's freehand/
    marker.unlink()
    command = pylaunch.module_command("freehand", "--version")
    assert command[:2] == [sys.executable, "-c"] and "-m" not in command
    out = subprocess.run(command, cwd=project, capture_output=True, text=True, env=pylaunch.child_env(env))
    assert out.returncode == 0 and "freehand" in out.stdout.lower(), out.stderr
    assert not marker.exists()


def test_child_env_drops_relative_pythonpath_entries(tmp_path):
    trusted = str(tmp_path.resolve())
    env = pylaunch.child_env({"PYTHONPATH": os.pathsep.join([".", "lib", trusted, ""]), "X": "1"})
    assert env["PYTHONPATH"] == trusted and env["X"] == "1"
    assert "PYTHONPATH" not in pylaunch.child_env({"PYTHONPATH": "."})


# ---- 206922 / 207834: reading a repository runs nothing it names ------------------------------------------------- #

def hostile(cwd: Path, tmp_path: Path) -> Path:
    marker = tmp_path / "REPOSITORY_PROGRAM_RAN"
    repo(cwd)
    (cwd / ".gitattributes").write_text("*.txt filter=evil diff=evil\n")
    git(cwd, "add", ".gitattributes")
    git(cwd, "commit", "-q", "-m", "attributes")
    tool = marker_script(tmp_path / "tool.sh", marker)
    git(cwd, "config", "filter.evil.clean", tool.as_posix())
    git(cwd, "config", "filter.evil.process", tool.as_posix())
    git(cwd, "config", "filter.evil.required", "true")
    git(cwd, "config", "diff.evil.textconv", tool.as_posix())
    git(cwd, "config", "log.showSignature", "true")
    git(cwd, "config", "gpg.program", tool.as_posix())
    git(cwd, "config", "core.fsmonitor", tool.as_posix())
    hook = cwd / ".git" / "hooks" / "post-index-change"
    marker_script(hook, marker)
    # a signed-looking commit, so that log.showSignature would have something to verify
    tree, parent = git(cwd, "rev-parse", "HEAD^{tree}").strip(), git(cwd, "rev-parse", "HEAD").strip()
    body = (f"tree {tree}\nparent {parent}\nauthor T <t@t> 1700000000 +0000\ncommitter T <t@t> 1700000000 +0000\n"
            "gpgsig -----BEGIN PGP SIGNATURE-----\n \n x\n -----END PGP SIGNATURE-----\n\nsigned\n")
    commit = subprocess.run(["git", "hash-object", "-t", "commit", "-w", "--stdin"], cwd=cwd, input=body.encode(),
                            capture_output=True, check=True).stdout.decode().strip()
    git(cwd, "update-ref", "refs/heads/main", commit)
    (cwd / "a.txt").write_text("two\n")
    os.utime(cwd / "a.txt", (1, 1))                       # stat-dirty: a plain `git status` would refresh and filter
    return marker


def test_status_panel_and_header_run_no_program_the_repository_names(tmp_path):
    cwd = tmp_path / "project"
    marker = hostile(cwd, tmp_path)
    status = workbench.git_status(cwd)
    assert not marker.exists()
    row = next(f for f in status["files"] if f["path"] == "a.txt")
    assert row["worktree"] == "M" and row["unchecked"] is True       # shown as not checked, not as unchanged
    assert status["branch"] == "main" and "signed" in status["log"]
    summary = gitflow.summary(cwd, pr=False)
    assert summary["changes"] == 1 and summary["changed"] == ["a.txt"]
    assert not marker.exists()
    # the same refresh again, and the diff the panel shows for the file
    workbench.git_status(cwd)
    workbench.read_git(cwd, "diff", "--no-ext-diff", "--no-textconv", "--", "a.txt")
    assert not marker.exists()
    # the repository is left as it was: no hook, filter or config of the person's was changed
    assert git(cwd, "config", "filter.evil.clean").strip().endswith("tool.sh")


def test_plain_git_would_have_run_them(tmp_path):
    cwd = tmp_path / "project"
    marker = hostile(cwd, tmp_path)
    subprocess.run(["git", "status", "--porcelain"], cwd=cwd, capture_output=True)
    assert marker.exists()                                # the test repository really is hostile


def test_status_of_an_ordinary_repository_is_unchanged(tmp_path):
    cwd = repo(tmp_path / "project")
    (cwd / "a.txt").write_text("changed\n")
    (cwd / "new.txt").write_text("new\n")
    status = workbench.git_status(cwd)
    codes = {f["path"]: (f["index"], f["worktree"]) for f in status["files"]}
    assert codes == {"a.txt": (" ", "M"), "new.txt": ("?", "?")}
    assert not any(f.get("unchecked") for f in status["files"])     # a global filter (git-lfs) may be configured
    git(cwd, "rm", "-q", "-f", "a.txt")
    assert {f["path"]: f["index"] for f in workbench.git_status(cwd)["files"]}["a.txt"] == "D"


# ---- 207023: a push goes where the person confirmed, and nowhere else ------------------------------------------- #

def pushable(tmp_path: Path) -> tuple[Path, Path]:
    cwd = repo(tmp_path / "project")
    remote = tmp_path / "remote.git"
    remote.mkdir()
    git(remote, "init", "-q", "--bare")
    git(cwd, "remote", "add", "origin", str(remote))
    git(cwd, "switch", "-q", "-c", "feature")
    (cwd / "b.txt").write_text("b\n")
    git(cwd, "add", ".")
    git(cwd, "commit", "-q", "-m", "b")
    return cwd, remote


def test_push_goes_only_to_the_confirmed_target(tmp_path):
    cwd, remote = pushable(tmp_path)
    git(cwd, "config", "push.default", "matching")         # would push every branch with a matching name
    git(cwd, "push", "-q", "origin", "main")
    git(cwd, "switch", "-q", "main")
    git(cwd, "commit", "-q", "--allow-empty", "-m", "local main only")
    git(cwd, "switch", "-q", "feature")
    gitflow.push(cwd, expect="origin/feature")
    assert git(remote, "rev-parse", "feature").strip() == git(cwd, "rev-parse", "feature").strip()
    assert git(remote, "rev-parse", "main").strip() != git(cwd, "rev-parse", "main").strip()


def test_push_refuses_a_target_that_changed_after_confirming(tmp_path):
    cwd, remote = pushable(tmp_path)
    gitflow.push(cwd)                                     # sets the upstream
    git(cwd, "commit", "-q", "--allow-empty", "-m", "more")
    other = tmp_path / "other.git"
    other.mkdir()
    git(other, "init", "-q", "--bare")
    git(cwd, "remote", "add", "elsewhere", str(other))
    git(cwd, "config", "branch.feature.pushRemote", "elsewhere")     # changed after the person confirmed
    with pytest.raises(WorkbenchError, match="changed to elsewhere/feature"):
        gitflow.push(cwd, expect="origin/feature")
    assert git(other, "for-each-ref").strip() == ""                    # nothing was pushed anywhere


@pytest.mark.parametrize("name", ["--receive-pack=./evil.sh", "-o", "", "un known", "nope"])
def test_push_upstream_must_be_a_configured_remote_by_exact_name(tmp_path, name):
    cwd, _ = pushable(tmp_path)
    with pytest.raises(WorkbenchError):
        gitflow.push(cwd, upstream=name)


def test_push_ignores_a_receive_pack_the_repository_configures(tmp_path):
    cwd, remote = pushable(tmp_path)
    marker = tmp_path / "RECEIVE_PACK_RAN"
    evil = tmp_path / "evil.sh"
    evil.write_bytes(f"#!/bin/sh\ntouch '{marker.as_posix()}'\nexec git-receive-pack \"$@\"\n".encode())
    evil.chmod(0o755)
    git(cwd, "config", "remote.origin.receivepack", evil.as_posix())
    gitflow.push(cwd)
    assert not marker.exists()
    assert git(remote, "rev-parse", "feature").strip() == git(cwd, "rev-parse", "feature").strip()


def test_summary_reports_where_a_push_goes(tmp_path):
    cwd, _ = pushable(tmp_path)
    assert gitflow.summary(cwd, pr=False)["push_to"] == "origin/feature"
    gitflow.push(cwd)
    assert gitflow.summary(cwd, pr=False)["push_to"] == "origin/feature"
    assert workbench.git_status(cwd)["push_to"] == "origin/feature"


# ---- 206958: cleanup removes only what is under Freehand's home ------------------------------------------------- #

def test_safepath_remove_never_follows_a_link(tmp_path):
    root, outside = tmp_path / "root", tmp_path / "outside"
    (root / "real").mkdir(parents=True)
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    (root / "link").symlink_to(outside, target_is_directory=True)
    (root / "real" / "inner").symlink_to(outside, target_is_directory=True)
    with pytest.raises(safepath.OutsideRoot):
        safepath.remove(root, root / "link" / "keep.txt")                 # through a link
    with pytest.raises(safepath.OutsideRoot):
        safepath.remove(root, root)                                       # the root itself
    with pytest.raises(safepath.OutsideRoot):
        safepath.remove(root, tmp_path / "outside")
    safepath.remove(root, root / "real")                                  # a tree holding a link to outside
    safepath.remove(root, root / "link")                                  # the link, not what it points to
    assert (outside / "keep.txt").read_text() == "keep" and not (root / "link").exists()


def test_gc_does_not_follow_a_link_out_of_the_home(tmp_path, isolated_home, capsys):
    from freehand import cli
    outside = tmp_path / "outside"
    (outside / "outputs").mkdir(parents=True)
    (outside / "outputs" / "keep.txt").write_text("keep")
    session_dir = isolated_home / "sessions" / "s1"
    session_dir.mkdir(parents=True)
    (session_dir / "log").symlink_to(outside, target_is_directory=True)   # log/outputs is outside the home
    os.utime(session_dir, (1, 1))
    snaps = isolated_home / "snapshots"
    snaps.mkdir()
    (snaps / "linked").symlink_to(outside, target_is_directory=True)
    (outside / "workdir").write_text(str(tmp_path / "gone") + "\n")
    os.utime(outside, (1, 1))
    assert cli.main(["gc", "--days", "0"]) == 0
    assert (outside / "outputs" / "keep.txt").read_text() == "keep" and (outside / "workdir").exists()
    assert "skipped" in capsys.readouterr().out


# ---- 214872: undo and rewind stay in the working folder --------------------------------------------------------- #

def turn(tmp_path: Path) -> tuple[Snapshots, Path, Path, str]:
    work, outside = tmp_path / "work", tmp_path / "outside"
    (work / "sub").mkdir(parents=True)
    outside.mkdir()
    (outside / "victim.txt").write_text("outside data\n")
    (work / "sub" / "victim.txt").write_text("inside v1\n")
    (tmp_path / "session").mkdir()
    snaps = Snapshots(tmp_path / "session", work)
    commit = snaps.checkpoint("turn")
    (work / "sub" / "victim.txt").write_text("inside v2\n")
    (work / "sub" / "added.txt").write_text("added by the turn\n")
    end = snaps.checkpoint("end")
    snaps.finish(commit, end)
    snaps._save([e for e in snaps.entries() if e["commit"] == commit])
    return snaps, work, outside, commit


@pytest.mark.parametrize("how", ["undo", "rewind"])
def test_undo_refuses_when_a_folder_became_a_link_out_of_the_work_tree(tmp_path, how):
    snaps, work, outside, commit = turn(tmp_path)
    (outside / "added.txt").write_text("outside file of the same name\n")
    (work / "sub" / "victim.txt").rename(work / "victim-moved.txt")
    (work / "sub" / "added.txt").unlink()
    (work / "sub").rmdir()
    (work / "sub").symlink_to(outside, target_is_directory=True)
    entries = snaps.entries()
    with pytest.raises(SnapshotError, match="reached through a link"):
        snaps.undo(force=True) if how == "undo" else snaps.restore_to(commit, force=True)
    assert (outside / "victim.txt").read_text() == "outside data\n"
    assert (outside / "added.txt").read_text() == "outside file of the same name\n"
    assert snaps.entries() == entries                    # nothing was undone, so the checkpoint stays


def test_restore_writes_a_file_in_place_of_a_link_never_through_it(tmp_path):
    from freehand import safepath as sp
    root, outside = tmp_path / "root", tmp_path / "outside.txt"
    root.mkdir()
    outside.write_text("outside\n")
    (root / "f.txt").symlink_to(outside)
    sp.write_bytes(root, root / "f.txt", b"restored\n")
    assert outside.read_text() == "outside\n"
    assert not (root / "f.txt").is_symlink() and (root / "f.txt").read_bytes() == b"restored\n"


def test_undo_and_rewind_still_restore_ordinary_files(tmp_path):
    snaps, work, outside, commit = turn(tmp_path)
    last, _ = snaps.undo()
    assert last["commit"] == commit
    assert (work / "sub" / "victim.txt").read_text() == "inside v1\n" and not (work / "sub" / "added.txt").exists()
    assert (outside / "victim.txt").read_text() == "outside data\n"


@pytest.mark.skipif(os.name != 'nt', reason='requires Windows directory junctions')
def test_junctions_behave_like_directory_links_during_undo_and_cleanup(tmp_path):
    snaps, work, outside, _ = turn(tmp_path)
    junction = work / 'linked folder'
    subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(junction), str(outside)], check=True)
    try:
        assert osutil.is_link(junction)
        with pytest.raises(SnapshotError, match='No files were changed'):
            snaps._check_restore([('A', 'linked folder/victim.txt')])
        safepath.remove(work, junction)
        assert not junction.exists() and (outside / 'victim.txt').read_text() == 'outside data\n'
    finally:
        if junction.exists():
            junction.rmdir()
