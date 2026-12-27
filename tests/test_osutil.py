"""What differs between Windows and POSIX (runtime/osutil.py): which bash, stopping a command with what it started,
file locks, and the Windows pseudo console of the integrated terminal. The Windows-only tests run on the Windows CI."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from freehand.runtime import osutil, shellenv

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")


def wait_for(condition, seconds=20.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return bool(condition())


# ---- bash ---------------------------------------------------------------------------------------------------------- #
def test_a_command_starts_in_the_directory_it_was_given_and_kill_tree_ends_what_it_started(tmp_path):
    bash = osutil.find_bash()
    assert bash, "the tests need bash (Git Bash on Windows)"
    late = tmp_path / "late.txt"
    # The background sleep is a grandchild: ending only bash would leave it to write the file.
    script = "pwd > here.txt; (sleep 3; echo late > late.txt) & sleep 60"
    proc = osutil.popen([bash, "-lc", script], cwd=str(tmp_path), stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=osutil.bash_env(dict(os.environ)))
    try:
        assert wait_for((tmp_path / "here.txt").exists)
        assert wait_for(lambda: (tmp_path / "here.txt").read_text().strip() != "")
        here = (tmp_path / "here.txt").read_text().strip()
        assert here.replace("\\", "/").rstrip("/").lower().endswith(tmp_path.name.lower())
    finally:
        osutil.kill_tree(proc)
    assert proc.wait(15) != 0
    osutil.kill_tree(proc)                      # already gone: nothing is raised
    time.sleep(4)
    assert not late.exists()


# (command, what it prints): what the command says, whichever way it reaches bash.
EXACT = [
    (r"""printf '%s\n' 'a\b' 'a\\b' 'end\' 'end\\' '"C:\\\\Users\\\\me"' '\\"' 'a\"b' "q\"q" """,
     r"""a\b|a\\b|end\|end\\|"C:\\\\Users\\\\me"|\\"|a\"b|q"q|"""),
    (r"""printf '%s\n' '*.md' '@x' '{a,b}' '~' '?' '[a]' '""' "''" 'two  spaces' """,
     r"""*.md|@x|{a,b}|~|?|[a]|""|''|two  spaces|"""),
    (r"""printf '%s\n' '中文 ünï ✓'""", "中文 ünï ✓|"),
    ("cat <<'EOF'\n" + r"""{"p": "C:\\\\Users\\\\x\\\\image.png", "q": "a\\"b"}""" + "\ntrailing backslash\\\nEOF",
     r"""{"p": "C:\\\\Users\\\\x\\\\image.png", "q": "a\\"b"}|trailing backslash\|"""),
    (r"""echo 'x' | sed 's/x/a\\b"c/'""", r"""a\b"c|"""),
    ("""echo "[${__FREEHAND_COMMAND-unset}][${__FREEHAND_COMMAND_FILE-unset}]"; env | grep -c '^__FREEHAND'; exit 7""",
     "[unset][unset]|0|"),
]


def run_bash(argv_for, command, cwd):
    env = osutil.bash_env(dict(os.environ))
    done = subprocess.run(argv_for(osutil.find_bash(), command, env), cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return done.returncode, done.stdout.decode("utf-8")


def evaluated(shell, command, env):
    return osutil._eval_argv(shell, "-lc", command, env)


@pytest.mark.parametrize("command,lines", EXACT, ids=[str(i) for i in range(len(EXACT))])
def test_bash_gets_a_command_exactly_as_written_backslashes_and_quotes_included(tmp_path, command, lines):
    """Git Bash halves the backslashes of a command passed as an argument, so on Windows the command travels in the
    environment and is evaluated. Either way the command must do what it says."""
    want = (7 if "exit 7" in command else 0, lines.replace("|", "\n"))
    assert run_bash(osutil.bash_argv, command, tmp_path) == want                  # how this system runs it
    assert run_bash(evaluated, command, tmp_path) == want                         # how Windows runs it


def test_a_command_too_long_for_the_environment_is_read_from_a_file_that_is_then_removed(tmp_path):
    body = 'line \\\\ "x" 中文\n' * 4000
    command = f"cat > copy.txt <<'EOF'\n{body}EOF\n" + 'echo "done [${__FREEHAND_COMMAND_FILE-unset}]"'
    env = osutil.bash_env(dict(os.environ))
    argv = evaluated(osutil.find_bash(), command, env)
    passed = Path(env["__FREEHAND_COMMAND_FILE"])
    assert passed.is_file() and command not in argv
    done = subprocess.run(argv, cwd=str(tmp_path), env=env, stdin=subprocess.DEVNULL, capture_output=True)
    assert (done.returncode, done.stdout.decode()) == (0, "done [unset]\n")
    assert (tmp_path / "copy.txt").read_bytes().decode("utf-8") == body
    assert not passed.exists()
    assert run_bash(osutil.bash_argv, "echo short", tmp_path) == (0, "short\n")


def test_a_background_command_outlives_the_command_that_started_it(tmp_path):
    """`nohup server &` is how a session starts something that keeps running: stopping is for what is still attached."""
    bash = osutil.find_bash()
    proc = osutil.popen([bash, "-lc", "(sleep 2; echo done > survived.txt) > /dev/null 2>&1 &"], cwd=str(tmp_path),
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        env=osutil.bash_env(dict(os.environ)))
    assert proc.wait(30) == 0
    del proc
    assert wait_for((tmp_path / "survived.txt").exists)


def test_windows_finds_git_bash_and_never_the_wsl_launcher(tmp_path, monkeypatch):
    monkeypatch.setattr(osutil, "WINDOWS", True)
    for variable in (osutil.BASH_ENV, "ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.delenv(variable, raising=False)
    git_root = tmp_path / "Git"
    (git_root / "cmd").mkdir(parents=True)
    (git_root / "bin").mkdir()
    (git_root / "cmd" / "git.exe").write_text("")
    bash = git_root / "bin" / "bash.exe"
    bash.write_text("")
    system32 = tmp_path / "Windows" / "System32"
    system32.mkdir(parents=True)
    (system32 / "bash.exe").write_text("")
    found = {"git": str(git_root / "cmd" / "git.exe"), "bash": str(system32 / "bash.exe")}
    monkeypatch.setattr(osutil.shutil, "which", lambda name: found.get(name))
    assert osutil.find_bash() == str(bash.resolve())            # beside git, although WSL's bash.exe is first on PATH
    found.pop("git")
    assert osutil.find_bash() is None                           # only the WSL launcher: not a shell for this system
    monkeypatch.setenv(osutil.BASH_ENV, found["bash"])
    assert osutil.find_bash() is None
    monkeypatch.delenv(osutil.BASH_ENV)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert osutil.find_bash() == str(bash)                      # the usual install folder, with git not on PATH
    other = tmp_path / "other-bash.exe"
    monkeypatch.setenv(osutil.BASH_ENV, str(other))
    assert osutil.find_bash() is None                           # named, and not there: said, not silently replaced
    other.write_text("")
    assert osutil.find_bash() == str(other)


def test_git_bash_is_told_not_to_change_directory_and_posix_gets_its_environment_untouched(monkeypatch):
    assert "CHERE_INVOKING" not in osutil.bash_env({"A": "1"}) or osutil.WINDOWS
    monkeypatch.setattr(osutil, "WINDOWS", True)
    assert osutil.bash_env({"A": "1"}) == {"A": "1", "CHERE_INVOKING": "1"}


def test_without_git_bash_on_windows_the_tool_says_what_to_install(tmp_path, monkeypatch):
    from fakes import make_session
    from freehand.runtime.agent import Agent
    agent = Agent(make_session(tmp_path, "http://127.0.0.1:1"))
    agent.start()
    monkeypatch.setattr(osutil, "WINDOWS", True)
    monkeypatch.setattr(osutil, "find_bash", lambda: None)
    out = agent.tool_bash({"command": "echo hi"}, 1)
    assert "Git for Windows" in out and "not run" in out


# ---- locks and files ----------------------------------------------------------------------------------------------- #
def test_a_lock_is_held_between_handles_and_released(tmp_path):
    assert osutil.can_lock()
    path = tmp_path / "x.lock"
    with open(path, "a+") as first, open(path, "a+") as second:
        osutil.lock(first, blocking=False)
        with pytest.raises(BlockingIOError):
            osutil.lock(second, blocking=False)
        with pytest.raises(BlockingIOError):
            osutil.lock(second.fileno(), exclusive=False, blocking=False)
        osutil.unlock(first)
        osutil.lock(second, exclusive=False, blocking=False)
        osutil.lock(first, exclusive=False, blocking=False)        # readers share
        osutil.unlock(first)
        osutil.unlock(second)
    with open(path, "a+") as third:
        osutil.lock(third, blocking=False)                          # closing released whatever was left


def test_a_lock_held_by_another_process_is_seen_and_waited_for(tmp_path):
    path = tmp_path / "x.lock"
    code = ("import sys, time; from freehand.runtime import osutil; f = open(sys.argv[1], 'a+'); osutil.lock(f); "
            "print('locked', flush=True); time.sleep(1.5)")
    holder = subprocess.Popen([sys.executable, "-c", code, str(path)], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "locked"
        with open(path, "a+") as mine:
            with pytest.raises(BlockingIOError):
                osutil.lock(mine, blocking=False)
            started = time.monotonic()
            osutil.lock(mine)                                       # blocks until the holder ends
            assert time.monotonic() - started > 0.3
            osutil.unlock(mine)
    finally:
        holder.wait(20)


def test_the_session_lock_is_outside_the_session_on_windows_only(tmp_path, monkeypatch):
    session, home = tmp_path / "work" / "20260101-000000-abc", tmp_path / "home"
    if not osutil.WINDOWS:
        assert osutil.session_lock_path(session, home) == session / ".state" / "session.lock"
    monkeypatch.setattr(osutil, "WINDOWS", True)
    path = osutil.session_lock_path(session, home)
    assert path.parent == home / "locks" and path.name.startswith(session.name + "-")
    assert path == osutil.session_lock_path(session, home)                      # stable
    assert path != osutil.session_lock_path(tmp_path / "elsewhere" / session.name, home)   # a same-named session


def test_replace_retries_while_windows_holds_the_destination(tmp_path, monkeypatch):
    src, dst = tmp_path / "a", tmp_path / "b"
    src.write_text("new")
    dst.write_text("old")
    real, calls = os.replace, []

    def busy(a, b):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(13, "in use")
        real(a, b)
    monkeypatch.setattr(osutil, "WINDOWS", True)
    monkeypatch.setattr(osutil.os, "replace", busy)
    osutil.replace(src, dst)
    assert dst.read_text() == "new" and len(calls) == 3


def test_a_command_line_keeps_the_backslashes_of_a_windows_path(monkeypatch):
    assert osutil.split_command("code --wait") == ["code", "--wait"]
    monkeypatch.setattr(osutil, "WINDOWS", True)
    assert osutil.split_command(r'"C:\Program Files\VS Code\code.exe" --wait') == [
        r"C:\Program Files\VS Code\code.exe", "--wait"]
    assert osutil.split_command(r"C:\tools\vim.exe") == [r"C:\tools\vim.exe"]


def test_programs_installed_as_cmd_files_are_found_on_windows(monkeypatch):
    assert osutil.resolve_command(["npx", "-y", "x"]) == ["npx", "-y", "x"] or osutil.WINDOWS
    monkeypatch.setattr(osutil, "WINDOWS", True)
    monkeypatch.setattr(osutil.shutil, "which", lambda name: r"C:\node\npx.cmd" if name == "npx" else None)
    assert osutil.resolve_command(["npx", "-y", "x"]) == [r"C:\node\npx.cmd", "-y", "x"]
    assert osutil.resolve_command(["missing"]) == ["missing"]


def test_the_core_environment_on_windows_keeps_what_programs_need_to_start(monkeypatch):
    env = {"Path": r"C:\Windows", "SystemRoot": r"C:\Windows", "USERPROFILE": r"C:\Users\a", "MY_API_KEY": "s"}
    assert shellenv.filter_env(env, {"inherit": "core"}) == ({} if not shellenv.WINDOWS else {
        k: v for k, v in env.items() if k != "MY_API_KEY"})
    monkeypatch.setattr(shellenv, "WINDOWS", True)
    assert shellenv.filter_env(env, {"inherit": "core"}) == {k: v for k, v in env.items() if k != "MY_API_KEY"}


# ---- the integrated terminal on Windows ---------------------------------------------------------------------------- #
@windows_only
def test_a_program_in_a_pseudo_console_is_read_to_its_end():
    from freehand import winpty
    pty = winpty.ConPty([os.environ.get("COMSPEC") or "cmd.exe", "/c", "echo conpty-works"], os.getcwd(),
                        dict(os.environ))
    out = b""
    while True:
        data = pty.read()
        if not data:
            break
        out += data
    assert b"conpty-works" in out
    assert pty.wait(10) == 0
    pty.dispose()
    assert pty.poll() == 0 and pty.read() == b""


@windows_only
def test_the_integrated_terminal_runs_what_is_typed_and_closes(tmp_path):
    from freehand.terminals import Terminal
    term = Terminal(tmp_path, "owner")
    try:
        term.resize(40, 120)
        term.write("echo fh-$((6*7))-mark\r")          # 42 in PowerShell and in bash; the echoed input has no 42
        assert wait_for(lambda: "fh-42-mark" in term.read()["output"], 30), term.read()["output"][-2000:]
        assert term.read()["exit"] is None
    finally:
        term.close()
    assert wait_for(lambda: term.read()["exit"] is not None)
    with pytest.raises(ValueError):
        term.write("echo no\r")


@windows_only
def test_editor_command_on_windows_cannot_be_turned_into_a_shell_command(tmp_path, monkeypatch):
    """An editor's command is a .cmd file there, which cmd.exe runs: a file name with & in it must stay a file name."""
    from freehand import server
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    seen = tmp_path / "seen.txt"
    # %* hands the arguments on as they were written, quotes included, as the editors' own .cmd files do
    (bin_dir / "code.cmd").write_text(f'@echo off\r\n>"{seen}" echo %*\r\n', encoding="utf-8")
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    target = tmp_path / "notes & copy nul pwned.txt"         # > and | cannot be in a file name there, & can
    target.write_text("x", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    server.linked_file_action(target, "editor", editor="code")
    wait_for(seen.exists)
    assert seen.read_text(encoding="utf-8").strip() == f'"{target}"'
    assert not (tmp_path / "pwned.txt").exists()
    percent = tmp_path / "100%PATH%.txt"
    percent.write_text("x", encoding="utf-8")
    with pytest.raises(server.ApiError):
        server.linked_file_action(percent, "editor", editor="code")


def test_files_read_as_bytes_keep_unix_line_endings(tmp_path):
    """The runtime sends prompt.md as its bytes and Git reads `alternates` as bytes: a Windows line ending in either
    would reach the model, or end the path of the repository whose objects a snapshot store borrows."""
    from freehand import session
    from freehand.snapshots import Snapshots
    d = session.create(tmp_path, interactive=True)
    assert b"\r" not in (d / "prompt.md").read_bytes()
    work = tmp_path / "repo"
    work.mkdir()
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    (work / "a.txt").write_text("a\n")
    (tmp_path / "s1").mkdir()
    store = Snapshots(tmp_path / "s1", work)
    assert store.checkpoint("first")
    assert b"\r" not in (store.git_dir / "objects" / "info" / "alternates").read_bytes()


def test_a_state_file_is_read_while_another_thread_keeps_replacing_it(tmp_path):
    """Windows refuses to open a file in the instant it is replaced; read at once, that is a file that is not there,
    and a list read as empty is then saved as empty."""
    path, stop, failed = tmp_path / "messages.json", threading.Event(), []
    records = [{"n": n, "text": "x" * 200} for n in range(50)]
    path.write_text(json.dumps(records), encoding="utf-8")

    def write():
        n = 0
        while not stop.is_set():
            n += 1
            tmp = tmp_path / f"messages.json.{n % 4}.tmp"
            tmp.write_text(json.dumps(records), encoding="utf-8")
            try:
                osutil.replace(tmp, path)
            except PermissionError:          # Windows, with the reader never letting go of the file for a second
                pass

    writer = threading.Thread(target=write, daemon=True)
    writer.start()
    try:
        end = time.time() + 1.5
        while time.time() < end:
            try:
                assert json.loads(osutil.read_text(path)) == records
            except OSError as exc:
                failed.append(exc)
                break
    finally:
        stop.set()
        writer.join(10)
    assert not failed


def test_a_file_that_is_not_there_is_said_at_once(tmp_path):
    began = time.time()
    with pytest.raises(FileNotFoundError):
        osutil.read_text(tmp_path / "none.json")
    assert time.time() - began < 0.2


def test_utf8_stdin_including_bom_and_crlf(monkeypatch):
    import io
    from freehand import cli
    stream = io.TextIOWrapper(io.BytesIO('任务\r\n'.encode('utf-8-sig')), encoding='cp1252')
    with monkeypatch.context() as m:
        m.setattr(sys, 'stdin', stream)
        cli.utf8_when_redirected()
    assert stream.read() == '任务\n'


def test_no_git_bash_cannot_fall_back_to_cmd(monkeypatch, tmp_path):
    from freehand import hooks
    monkeypatch.setattr(hooks, 'configured', lambda event: [{'command': 'echo demo', 'timeout_s': 1}])
    monkeypatch.setattr(osutil, 'WINDOWS', True)
    monkeypatch.setattr(osutil, 'find_bash', lambda: None)
    monkeypatch.setattr(subprocess, 'run', lambda *args, **kwargs: pytest.fail('must not launch another shell'))
    assert 'Git for Windows' in hooks.run_event('pre_bash', {}, tmp_path, blocking=True)
    assert hooks.run_event('post_bash', {}, tmp_path) is None


def test_git_bash_pasted_drive_path(tmp_path, monkeypatch):
    from freehand import inputs
    paths = []
    monkeypatch.setattr(inputs, "existing", lambda raw, cwd: paths.append(raw))
    monkeypatch.setattr(sys, "platform", "win32")
    inputs.image_path(r"/d/Some\ Folder/pic.png", tmp_path)
    assert paths[-1] == "d:/Some Folder/pic.png"


def test_console_backpressure_does_not_spin_or_block_close(monkeypatch):
    from types import SimpleNamespace
    from freehand import terminals
    terminal = terminals.Terminal.__new__(terminals.Terminal)
    terminal.console = True
    attempts = []
    def write(data):
        attempts.append(data)
        assert len(attempts) < 10
        return 2 if len(attempts) == 1 else 0
    terminal.process = SimpleNamespace(poll=lambda: None, write=write)
    ticks = iter([0, 0.1, 0.2, 0.3, 3])
    monkeypatch.setattr(terminals, 'time', SimpleNamespace(monotonic=lambda: next(ticks), sleep=lambda _: None))
    with pytest.raises(ValueError, match='input is blocked'):
        terminal.write('abcdef')
    assert attempts[:2] == [b'abcdef', b'cdef']


@windows_only
def test_default_powershell_starts_in_project_without_shell_override(tmp_path, monkeypatch):
    from freehand.terminals import Terminal, windows_shell
    monkeypatch.delenv('SHELL', raising=False)
    assert Path(windows_shell()[0]).stem.lower() in ('pwsh', 'powershell')
    folder = tmp_path / 'Sample Project'
    folder.mkdir()
    term = Terminal(folder, 'owner')
    try:
        term.write('Write-Output ("pwd-" + (Get-Location | Split-Path -Leaf) + "-ok")\r')
        assert wait_for(lambda: 'pwd-Sample Project-ok' in term.read()['output'], 30)
    finally:
        term.close()
    assert term.read()['exit'] is not None


def test_windows_checkpoint_and_turn_locks_allow_readers_but_block_removal(isolated_home, monkeypatch):
    from freehand import session
    from freehand.runtime import auth

    folder = session.create(None, interactive=True)
    monkeypatch.setattr(osutil, "WINDOWS", True)
    with session.checkpointing(folder), session.checkpointing(folder):
        assert len(list((auth.home() / "locks").glob("*.lock"))) == 1
        with pytest.raises(RuntimeError, match="checkpoint"):
            session.trash(folder)
        assert folder.is_dir()
    with session.locked(folder):
        with pytest.raises(RuntimeError, match="checkpoint"):
            with session.checkpointing(folder):
                pytest.fail("a checkpoint was allowed during deletion")
    assert session.trash(folder).is_dir() and not folder.exists()


def test_windows_personal_status_uses_git_bash_and_no_console(monkeypatch, tmp_path):
    from freehand import hooks
    from types import SimpleNamespace
    spec = {"command": "printf '%s' '当前目录'", "timeout_s": 3}
    monkeypatch.setattr(osutil, "WINDOWS", True)
    monkeypatch.setattr(osutil, "find_bash", lambda: "C:/Program Files/Git/bin/bash.exe")
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)

    def run(argv, **kwargs):
        assert not kwargs["shell"] and argv[:2] == [osutil.find_bash(), "-c"]
        assert kwargs["env"][osutil.COMMAND_ENV] == spec["command"]
        assert kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW
        assert kwargs["cwd"] == str(tmp_path)
        kwargs["stdout"].write("当前目录\r\n".encode())
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", run)
    assert hooks.run_status_line_command(spec, {}, tmp_path) == "当前目录"
    monkeypatch.setattr(osutil, "find_bash", lambda: None)
    assert hooks.run_status_line_command(spec, {}, tmp_path) is None
