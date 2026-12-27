"""Where Windows and POSIX differ for Freehand: which bash runs commands, how a command is stopped together with
everything it started, advisory file locks, and replacing a file another process may have open.

Standard library only, Python 3.9 (see agent.py). On POSIX every function here does what the code it replaced did.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import weakref
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:                    # Windows
    fcntl = None  # type: ignore[assignment]

WINDOWS = os.name == "nt"
BASH_ENV = "FREEHAND_BASH"
NO_BASH = ("no bash was found. Install Git for Windows (https://gitforwindows.org), which brings Git Bash, or set "
           f"{BASH_ENV} to the full path of bash.exe")

_CREATE_NO_WINDOW = 0x08000000
_CREATE_SUSPENDED = 0x00000004
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_LOCKFILE_FAIL_IMMEDIATELY = 0x1
_LOCKFILE_EXCLUSIVE_LOCK = 0x2
_ERROR_LOCK_VIOLATION = 33
_ERROR_IO_PENDING = 997
# One byte far past the end of any lock file: Windows range locks are mandatory, and this keeps the lock away from
# whatever is read or written in the file itself.
_LOCK_OFFSET_HIGH = 0x7FFFFFFF
_k32: Any = None
_ntdll: Any = None


def _kernel32() -> Any:
    global _k32, _ntdll
    if _k32 is None:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.AssignProcessToJobObject.restype = wintypes.BOOL
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.TerminateJobObject.restype = wintypes.BOOL
        k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k32.CloseHandle.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.LockFileEx.restype = wintypes.BOOL
        k32.LockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.c_void_p]
        k32.UnlockFileEx.restype = wintypes.BOOL
        k32.UnlockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        ntdll = ctypes.WinDLL("ntdll")  # type: ignore[attr-defined]
        ntdll.NtResumeProcess.restype = ctypes.c_long
        ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
        _k32, _ntdll = k32, ntdll
    return _k32


# ---- bash ---------------------------------------------------------------------------------------------------------- #
def _is_wsl_launcher(path: str) -> bool:
    """bash.exe in System32 (or the Store's alias) starts WSL: another file system and other tools, not this one."""
    low = path.replace("/", "\\").lower()
    return "\\system32\\" in low or "\\sysnative\\" in low or "\\windowsapps\\" in low


def find_bash() -> str | None:
    """The shell commands run in, or None when there is none. On Windows this is Git Bash: FREEHAND_BASH when set,
    else the bash.exe of the Git for Windows that `git` on PATH belongs to, else its usual install directories, else
    a bash on PATH that is not the WSL launcher."""
    if not WINDOWS:
        return shutil.which("bash") or shutil.which("sh")
    named = os.environ.get(BASH_ENV)
    if named:
        return named if not _is_wsl_launcher(named) and Path(named).is_file() else None
    candidates = []
    git = shutil.which("git")
    if git:
        # <root>\cmd\git.exe and <root>\bin\git.exe, or <root>\mingw64\bin\git.exe
        location = Path(git).resolve().parent
        candidates += [location.parent / "bin" / "bash.exe", location.parent.parent / "bin" / "bash.exe"]
    for variable in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        if os.environ.get(variable):
            candidates.append(Path(os.environ[variable]) / "Git" / "bin" / "bash.exe")
    if os.environ.get("LOCALAPPDATA"):
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Git" / "bin" / "bash.exe")
    for candidate in candidates:
        if candidate.is_file() and not _is_wsl_launcher(str(candidate)):
            return str(candidate)
    found = shutil.which("bash")
    return found if found and not _is_wsl_launcher(found) else None


def bash_env(env: dict[str, str]) -> dict[str, str]:
    """The environment for `bash -lc`. Git Bash's login profile changes to $HOME unless CHERE_INVOKING is set, and a
    command must start in the working directory it was given."""
    if WINDOWS:
        env.setdefault("CHERE_INVOKING", "1")
    return env


COMMAND_ENV = "__FREEHAND_COMMAND"
# What Git Bash is asked to run instead of the command itself; neither has a backslash (see bash_argv). The text is
# kept in a variable of the shell, not of its environment, so that a syntax error quotes the command and nothing else.
_EVAL = '__fh=$__FREEHAND_COMMAND; unset __FREEHAND_COMMAND; eval "$__fh"'
_EVAL_FILE = ('__fh=$(<"$__FREEHAND_COMMAND_FILE"); rm -f "$__FREEHAND_COMMAND_FILE"; unset __FREEHAND_COMMAND_FILE; '
              'eval "$__fh"')
_ENV_VALUE_MAX = 30000              # Windows: 32767 characters for one variable, and for a whole command line


def bash_argv(shell: str, command: str, env: dict[str, str], login: bool = True) -> list[str]:
    """The arguments that make *shell* run *command*; *env* is the environment the shell will be started with.

    POSIX: `bash -lc command`. On Windows the command cannot be an argument: Git Bash reads its command line by
    rules of its own, under which two backslashes inside quotes are one, so `printf 'a\\\\b'` would print a\\b. The
    command travels in the environment instead (in a file when it is too long for that) and bash is told to eval
    it; the variable has left the environment before the command starts."""
    flag = "-lc" if login else "-c"
    if not WINDOWS:
        return [shell, flag, command]
    return _eval_argv(shell, flag, command, env)


def _eval_argv(shell: str, flag: str, command: str, env: dict[str, str]) -> list[str]:
    if len(command.encode("utf-16-le", "surrogatepass")) // 2 <= _ENV_VALUE_MAX:
        env[COMMAND_ENV] = command
        return [shell, flag, _EVAL]
    fd, name = tempfile.mkstemp(prefix="freehand-command-", suffix=".sh")
    with os.fdopen(fd, "wb") as f:
        f.write(command.encode("utf-8", "surrogateescape"))
    env[COMMAND_ENV + "_FILE"] = name.replace("\\", "/")
    return [shell, flag, _EVAL_FILE]


# ---- a command and everything it starts ---------------------------------------------------------------------------- #
def popen(argv: Any, **kwargs: Any) -> "subprocess.Popen[Any]":
    """subprocess.Popen for a command that kill_tree() must be able to end together with what it started.

    POSIX: the command leads a new session, so its process group can be signalled. Windows: it runs without a console
    window of its own and inside a job object. The job does not end with Freehand or with the command, so a server
    started in the background with `nohup ... &` outlives both, as it does on POSIX."""
    if not WINDOWS:
        kwargs.setdefault("start_new_session", True)
        return subprocess.Popen(argv, **kwargs)
    flags = kwargs.pop("creationflags", 0) | _CREATE_NO_WINDOW
    try:
        k32 = _kernel32()
        job = k32.CreateJobObjectW(None, None)
    except (OSError, AttributeError):
        job = None
    if not job:
        return subprocess.Popen(argv, creationflags=flags, **kwargs)
    # Suspended until it is in the job: otherwise a child it starts at once could be outside of it.
    try:
        proc = subprocess.Popen(argv, creationflags=flags | _CREATE_SUSPENDED, **kwargs)
    except BaseException:
        k32.CloseHandle(job)
        raise
    handle = int(proc._handle)  # type: ignore[attr-defined]
    if k32.AssignProcessToJobObject(job, handle):
        proc._freehand_job = job  # type: ignore[attr-defined]
        weakref.finalize(proc, k32.CloseHandle, job)
    else:
        k32.CloseHandle(job)
    if _ntdll.NtResumeProcess(handle) != 0:
        proc.kill()
        proc.wait()
        raise OSError(f"could not start {argv!r}: the process stayed suspended")
    return proc


def wait(proc: Any, timeout: float | None = None) -> int:
    """proc.wait(timeout). Windows cannot interrupt a wait in the kernel, so Ctrl-C would only arrive once the command
    had ended; there the wait is taken in short pieces."""
    if not WINDOWS:
        return proc.wait(timeout=timeout)
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        left = None if deadline is None else deadline - time.monotonic()
        if left is not None and left <= 0:
            raise subprocess.TimeoutExpired(proc.args, timeout)
        try:
            return proc.wait(timeout=0.1 if left is None else min(0.1, left))
        except subprocess.TimeoutExpired:
            continue


def kill_tree(proc: Any, sig: int | None = None) -> None:
    """End the command started with popen() and what it started. `sig` is the POSIX signal (SIGKILL when None);
    Windows has no polite request for a process without a window, so there the tree is always terminated. Nothing
    is raised when the command is already gone."""
    if not WINDOWS:
        try:
            os.killpg(proc.pid, signal.SIGKILL if sig is None else sig)
        except (ProcessLookupError, PermissionError):
            pass
        return
    job = getattr(proc, "_freehand_job", None)
    if job and _kernel32().TerminateJobObject(job, 1):
        return
    if proc.poll() is None:
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=15,
                           creationflags=_CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass


# ---- advisory locks ------------------------------------------------------------------------------------------------ #
def can_lock() -> bool:
    return fcntl is not None or WINDOWS


def _overlapped() -> Any:
    import ctypes
    from ctypes import wintypes

    class Overlapped(ctypes.Structure):
        _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p), ("Offset", wintypes.DWORD),
                    ("OffsetHigh", wintypes.DWORD), ("hEvent", wintypes.HANDLE)]

    return Overlapped(None, None, 0, _LOCK_OFFSET_HIGH, None)


def lock(f: Any, exclusive: bool = True, blocking: bool = True) -> None:
    """Lock an open file (a file object or a descriptor) as flock does: for the whole file, between processes and
    between separately opened handles, released by unlock() or when the file is closed. Raises BlockingIOError when
    `blocking` is false and someone else holds it. Does nothing where no lock is available."""
    fd = f if isinstance(f, int) else f.fileno()
    if fcntl is not None:
        fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | (0 if blocking else fcntl.LOCK_NB))
        return
    if not WINDOWS:
        return
    import ctypes
    import msvcrt
    k32 = _kernel32()
    handle = msvcrt.get_osfhandle(fd)  # type: ignore[attr-defined]
    flags = _LOCKFILE_FAIL_IMMEDIATELY | (_LOCKFILE_EXCLUSIVE_LOCK if exclusive else 0)
    while True:
        overlapped = _overlapped()
        if k32.LockFileEx(handle, flags, 0, 1, 0, ctypes.byref(overlapped)):
            return
        error = ctypes.get_last_error()  # type: ignore[attr-defined]
        if error not in (_ERROR_LOCK_VIOLATION, _ERROR_IO_PENDING):
            raise OSError(None, ctypes.FormatError(error).strip(), None, error)  # type: ignore[attr-defined]
        if not blocking:
            raise BlockingIOError(f"the file is locked by another process (Windows error {error})")
        time.sleep(0.05)                # polled rather than waited for in the kernel, so Ctrl-C still gets through


def unlock(f: Any) -> None:
    fd = f if isinstance(f, int) else f.fileno()
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return
    if not WINDOWS:
        return
    import ctypes
    import msvcrt
    overlapped = _overlapped()
    _kernel32().UnlockFileEx(msvcrt.get_osfhandle(fd), 0, 1, 0, ctypes.byref(overlapped))  # type: ignore[attr-defined]


def session_lock_path(session_dir: Path, home: Path) -> Path:
    """The lock file of a session. POSIX: inside the session, where it has always been. Windows cannot move a folder
    while a file in it is open, and a session is moved to the trash under its lock, so there the lock lives under
    locks/ in Freehand's home, named after the session and where it is."""
    if not WINDOWS:
        return session_dir / ".state" / "session.lock"
    where = os.path.normcase(os.path.abspath(str(session_dir)))
    return home / "locks" / f"{session_dir.name}-{hashlib.sha256(where.encode('utf-8')).hexdigest()[:12]}.lock"


# ---- files --------------------------------------------------------------------------------------------------------- #
def is_link(path: Path) -> bool:
    """Python before 3.12 has no is_junction(), and is_symlink() misses directory junctions."""
    if not WINDOWS:
        return path.is_symlink()
    try:
        return bool(getattr(path.lstat(), "st_reparse_tag", 0))
    except (FileNotFoundError, NotADirectoryError):
        return False


def replace(src: Any, dst: Any) -> None:
    """os.replace. On Windows the destination cannot be replaced in the instant another process (or a virus scanner)
    has it open, so that is retried for a short while instead of failing a save."""
    if not WINDOWS:
        os.replace(src, dst)
        return
    for attempt in range(40):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.025)


def _read(path: Path, binary: bool) -> Any:
    # Windows can briefly deny reads while a state file is replaced. Do not treat it as missing or corrupt.
    for attempt in range(40):
        try:
            return path.read_bytes() if binary else path.read_text(encoding="utf-8")
        except PermissionError:
            if not WINDOWS or attempt == 39:
                raise
            time.sleep(0.005 if attempt < 20 else 0.02)
    raise AssertionError("unreachable")


def read_bytes(path: Any) -> bytes:
    return _read(Path(path), True)


def read_text(path: Any) -> str:
    return _read(Path(path), False)


def split_command(raw: str) -> list[str]:
    """A command line a person wrote ($EDITOR, an MCP server) as arguments. POSIX rules eat the backslashes of a
    Windows path, so there the words are split on spaces outside double quotes and the quotes dropped."""
    import shlex
    if not WINDOWS:
        return shlex.split(raw)
    # Keep POSIX grouping (including NAME="two words" and empty arguments), but a backslash is literal.
    words = shlex.shlex(raw, posix=True)
    words.whitespace_split = True
    words.commenters = words.escape = ""
    words.quotes = '"'
    return list(words)


def resolve_command(argv: list[str]) -> list[str]:
    """argv with its program resolved the way a shell would. Windows starts only .exe files by bare name, and what
    npm installs (npx, codex) are .cmd files, so there the program is looked up on PATH with its extensions."""
    if WINDOWS and argv and not os.path.dirname(argv[0]):
        found = shutil.which(argv[0])
        if found:
            return [found, *argv[1:]]
    return argv


def popen_detached(argv: Any, **kwargs: Any) -> "subprocess.Popen[Any]":
    """Start a process that outlives this one and its terminal (the background server, an MCP daemon).

    POSIX: its own session. Windows: a hidden console of its own, so that closing the terminal or Ctrl-C there does
    not reach it and the programs it runs open no window; and outside the job of whatever started Freehand where
    that job allows it, so the server does not end with the terminal tab or the desktop app."""
    if not WINDOWS:
        kwargs.setdefault("start_new_session", True)
        return subprocess.Popen(argv, **kwargs)
    flags = kwargs.pop("creationflags", 0) | _CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore
    try:
        return subprocess.Popen(argv, creationflags=flags | _CREATE_BREAKAWAY_FROM_JOB, **kwargs)
    except PermissionError:             # the job does not let its processes leave
        return subprocess.Popen(argv, creationflags=flags, **kwargs)


def abort_socket(sock: Any) -> None:
    """Wake a thread that waits on sock in connect, a handshake or a read, without waiting for its timeout.

    shutdown() does that on POSIX. Winsock leaves a read that is already waiting where it is, and only closing the
    handle ends it; close() does not close while a file made from the socket is open, so the handle is taken from
    the socket and closed."""
    if sock is None:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        if not WINDOWS:
            try:
                sock.close()
            except OSError:
                pass
            return
    if WINDOWS:
        try:
            socket.close(sock.detach())
        except (OSError, ValueError):
            pass
