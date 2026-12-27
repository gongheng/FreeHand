"""User-operated PTYs. They do not send commands or output to the agent."""
from __future__ import annotations

import codecs
import os
import select
import signal
import struct
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from freehand.runtime import pylaunch


def windows_shell() -> list[str]:
    """The shell of a terminal the person opens on Windows: $SHELL when it names a program (Git Bash sets it for what
    is started from it), else PowerShell as the system's own terminal starts it, else cmd."""
    import shutil
    named = os.environ.get("SHELL")
    if named and Path(named).is_file():
        return [named, "--login", "-i"] if Path(named).stem.lower() in ("bash", "zsh", "sh") else [named]
    for name in ("pwsh", "powershell"):
        found = shutil.which(name)
        if found:
            return [found, "-NoLogo"]
    return [os.environ.get("COMSPEC") or "cmd.exe"]


class Terminal:
    def __init__(self, cwd: Path, owner: str) -> None:
        if os.name not in ("posix", "nt"):
            raise ValueError("Integrated terminals require macOS, Linux or Windows.")
        self.id, self.owner, self.cwd, self.name = uuid.uuid4().hex, owner, str(cwd), ""
        self.lock = threading.Lock()
        self.output, self.offset = "", 0
        self.started = time.time()
        self.console = os.name == "nt"     # a Windows pseudo console in place of a PTY's file descriptor
        if self.console:
            from freehand import winpty
            try:
                # Git Bash's login profile otherwise changes directory to the user's home.
                env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor", "CHERE_INVOKING": "1"}
                self.process: Any = winpty.ConPty(windows_shell(), str(cwd), env, 30, 100)
            except OSError as exc:
                raise ValueError(str(exc)) from None
            threading.Thread(target=self._read, daemon=True, name="freehand-terminal").start()
            return
        import fcntl
        import termios
        self.fd, slave = os.openpty()
        try:
            os.set_blocking(self.fd, False)
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
            shell = os.environ.get("SHELL") or "/bin/bash"
            env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor"}
            command = ([sys.executable, "__terminal__", shell] if getattr(sys, "frozen", False)
                       else pylaunch.module_command("freehand.terminal_child", shell))
            self.process = subprocess.Popen(command, cwd=cwd, stdin=slave, stdout=slave, stderr=slave,
                                            start_new_session=True, env=env)
        except BaseException:
            os.close(self.fd)
            raise
        finally:
            os.close(slave)
        threading.Thread(target=self._read, daemon=True, name="freehand-terminal").start()

    def _read(self) -> None:
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        try:
            while True:
                if self.console:
                    data = self.process.read(16384)
                else:
                    select.select([self.fd], [], [])
                    try:
                        data = os.read(self.fd, 16384)
                    except BlockingIOError:
                        continue
                if not data:
                    break
                with self.lock:
                    self.output += decoder.decode(data)
                    cut = max(0, len(self.output) - 1_000_000)
                    self.output = self.output[cut:]
                    self.offset += cut
        except OSError:
            pass
        finally:
            self.process.wait()
            if self.console:
                self.process.dispose()
            else:
                os.close(self.fd)

    def read(self, after: int = 0) -> dict[str, Any]:
        with self.lock:
            return {"id": self.id, "cwd": self.cwd, "owner": self.owner, "started": self.started, "name": self.name,
                    "output": self.output[max(0, after - self.offset):], "reset": after < self.offset,
                    "cursor": self.offset + len(self.output), "exit": self.process.poll()}

    def write(self, text: str) -> None:
        if self.process.poll() is not None:
            raise ValueError("This terminal has exited. Start a new terminal.")
        data = text.encode()
        if len(data) > 65536:
            raise ValueError("Terminal input is limited to 64 KB.")
        deadline = time.monotonic() + 2
        while data:
            if time.monotonic() >= deadline:
                raise ValueError("Terminal input is blocked; only part of the paste may have been accepted.")
            try:
                if self.console:
                    count = self.process.write(data)
                    if not count:
                        time.sleep(0.01)
                else:
                    count = os.write(self.fd, data)
                data = data[count:]
            except BlockingIOError:
                select.select([], [self.fd], [], 0.1)
            except OSError:
                raise ValueError("This terminal has closed.") from None

    def resize(self, rows: int, cols: int) -> None:
        if self.console:
            self.process.resize(rows, cols)
            return
        import fcntl
        import termios
        if self.process.poll() is None:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ,
                        struct.pack("HHHH", max(2, min(rows, 200)), max(10, min(cols, 500)), 0, 0))
            os.killpg(self.process.pid, signal.SIGWINCH)

    def close(self) -> None:
        if self.process.poll() is not None:
            return
        if self.console:
            try:
                self.process.close()
            except subprocess.TimeoutExpired:
                pass
            return
        try:
            os.killpg(self.process.pid, signal.SIGHUP)
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait(timeout=2)
        except ProcessLookupError:
            pass
