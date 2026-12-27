"""Standard-library transport to the optional, out-of-process official Copilot SDK."""
from __future__ import annotations

import atexit
import importlib.util
import json
import os
import queue
import re
import shlex
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Iterator

try:
    from . import auth, osutil, pylaunch
except ImportError:
    import auth
    import osutil
    import pylaunch

IDLE_SECONDS = 60
INSTALL = ('Install Copilot support with Python 3.11+: uv tool install --python 3.12 "freehand-ai[copilot]". '
           "The desktop app uses that installation when both are the same version.")


class CopilotError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# PATH may include a project virtualenv. Only discover launchers in the standard installation directories.
INSTALL_DIRS = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")
DISCOVERY_SECONDS = 5
RECHECK_SECONDS = 30             # the SDK may be installed while the app's server keeps running
_checked: dict[str, tuple[float, str]] = {}


def child_env() -> dict[str, str]:
    """The environment for another Python, without the library path a packaged app sets for itself on Linux."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False) and "LD_LIBRARY_PATH" in env:
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is None:
            env.pop("LD_LIBRARY_PATH")
        else:
            env["LD_LIBRARY_PATH"] = original
    return env


def launcher_python(launcher: str) -> str | None:
    """The interpreter a `freehand` script installed by uv, pipx or pip runs on."""
    if not os.path.isfile(launcher):
        return None
    try:
        with open(launcher, "rb") as f:
            if f.read(2) != b"#!":
                return None
            first = f.readline(4096).decode().strip()
            if os.path.basename(first) == "sh":  # uv and pip write this for a long path or one with spaces
                words = shlex.split(f.readline(4096).decode())
                first = words[1] if len(words) > 1 and words[0] == "exec" else ""
    except (OSError, ValueError):
        return None
    if not os.path.isabs(first) or not re.fullmatch(r"python(?:[0-9]+(?:\.[0-9]+)?t?)?", os.path.basename(first)):
        return None
    return first if os.path.isfile(first) else None


def app_version() -> str:
    try:
        from .agent import VERSION
    except ImportError:
        from agent import VERSION
    return VERSION


def sdk_version(python: str, *, deadline: float | None = None) -> str:
    """The Freehand version that interpreter has along with the SDK, or "" when it cannot run the adapter at all."""
    checked = _checked.get(python)
    # Every answer expires: the person may install, upgrade or remove it while the app's server keeps running.
    if checked and time.monotonic() - checked[0] < RECHECK_SECONDS:
        return checked[1]
    # Explaining a failed lookup must not launch a second set of probes.
    if deadline is None:
        return ""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return ""
    try:
        run = subprocess.run([python, "-I", "-c", "import copilot, freehand; print(freehand.__version__)"],
                             capture_output=True, text=True, timeout=remaining, env=child_env())
        version = run.stdout.strip() if run.returncode == 0 else ""
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        version = ""
    _checked[python] = (time.monotonic(), version)
    return version


def installed_pythons() -> Iterator[str]:
    for directory in INSTALL_DIRS:
        path = os.path.expanduser(directory)
        if os.path.isabs(path):
            python = launcher_python(os.path.join(path, "freehand"))
            if python:
                yield python


def installed_python() -> str | None:
    """An installation the adapter can run on. Its protocol needs this same version of Freehand."""
    deadline = time.monotonic() + DISCOVERY_SECONDS
    return next((p for p in installed_pythons() if sdk_version(p, deadline=deadline) == app_version()), None)


def install_hint() -> str:
    """What the person has to do when nothing here can run the adapter."""
    if not getattr(sys, "frozen", False):
        return INSTALL
    found = next(filter(None, map(sdk_version, installed_pythons())), "")
    mine = app_version()
    if not found or found == mine:
        return INSTALL
    older = [int(n) for n in re.findall(r"\d+", found)] < [int(n) for n in re.findall(r"\d+", mine)]
    action = "Update it: uv tool upgrade freehand-ai" if older else "Update the desktop app to use it."
    return f"The installed freehand command is version {found}, but this app is {mine}. {action}"


def interpreter() -> str | None:
    """The Python that can run the SDK adapter. A packaged app is not one: it looks for the person's installation."""
    python = os.environ.get("FREEHAND_COPILOT_PYTHON")
    if python:
        return python
    if getattr(sys, "frozen", False):
        return installed_python()
    if sys.version_info >= (3, 11) and importlib.util.find_spec("copilot") is not None:
        return sys.executable
    return None


def available() -> bool:
    return interpreter() is not None


def cached_status() -> dict[str, Any]:
    try:
        data = json.loads(osutil.read_text((auth.home() / "copilot-status.json")))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def remember(status: dict[str, Any]) -> None:
    # Only display metadata lives here. Credentials remain in the official runtime's credential store.
    data = {"authenticated": bool(status.get("authenticated")), "login": str(status.get("login") or "")}
    path = auth.home() / "copilot-status.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with temp.open("w", encoding="utf-8") as f:
            json.dump(data, f)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def storage() -> Any:
    """Where the official runtime keeps a device-code sign-in. Freehand starts it with its system keychain turned
    off, so the sign-in is a file here and the person is asked before one is written."""
    return auth.home() / "copilot-sdk"


def storage_notice() -> str:
    return ("Freehand runs the official Copilot runtime with its system keychain turned off, so your GitHub sign-in "
            f"is kept in a file under {storage()} instead of the keychain.")


def ready() -> bool:
    return available() and (bool(cached_status().get("authenticated")) or any(
        os.environ.get(k) for k in ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN")))


class Bridge:
    def __init__(self) -> None:
        self.process: Any = None
        self.events: Any = queue.Queue()
        self.lock = threading.Lock()
        self.identity: Any = None
        self.idle: Any = None

    def start(self) -> None:
        try:
            metadata = (auth.home() / "copilot-status.json").stat()
            identity = (metadata.st_ino, metadata.st_mtime_ns)
        except OSError:
            identity = None
        if self.process is not None:
            if self.process.poll() is None and self.identity == identity:
                return
            self.close()
        self.identity = identity
        if not available():
            raise CopilotError(install_hint())
        env = child_env()
        # A Copilot connection must not silently become BYOK or a private HTTP proxy through ambient settings.
        for key in list(env):
            if key.startswith("COPILOT_PROVIDER") or key in ("GITHUB_COPILOT_API_TOKEN", "COPILOT_API_URL"):
                env.pop(key)
        python = interpreter()
        if not python and getattr(sys, "frozen", False):     # it went away since available() looked
            raise CopilotError(install_hint())
        python = python or sys.executable
        # -I: a found installation must import its own Freehand, not whatever the project folder or PYTHONPATH holds.
        found = getattr(sys, "frozen", False) and not env.get("FREEHAND_COPILOT_PYTHON")
        try:
            command = pylaunch.module_command("freehand.copilot_bridge", python=python)
            command[1:1] = (["-I"] if found else []) + ["-u"]
            proc = osutil.popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, encoding="utf-8", env=pylaunch.child_env(env))
        except OSError:
            raise CopilotError("Could not start the Copilot SDK adapter. " + INSTALL) from None
        self.process = proc
        atexit.register(self.close)
        events: Any = queue.Queue()
        self.events = events

        def read() -> None:
            try:
                for line in proc.stdout:
                    try:
                        message = json.loads(line)
                    except ValueError:
                        events.put({"error": "The Copilot adapter sent an invalid response."})
                        return
                    events.put(message)
            except (OSError, ValueError):
                pass
            finally:
                events.put({"error": "The Copilot adapter stopped. Check its installation. " + INSTALL})
        threading.Thread(target=read, name="freehand-copilot", daemon=True).start()

    def request(self, operation: str, data: dict[str, Any] | None = None, *, timeout: float = 300,
                notify: Callable[[dict[str, Any]], Any] | None = None,
                check: Callable[[], Any] | None = None) -> Any:
        with self.lock:
            if self.idle:
                self.idle.cancel()
            self.start()
            try:
                proc, events = self.process, self.events
                payload = json.dumps({"operation": operation, **(data or {})}) + "\n"

                def write() -> None:
                    try:
                        proc.stdin.write(payload)
                        proc.stdin.flush()
                    except (OSError, ValueError):
                        events.put({"error": "Could not send the request to the Copilot adapter."})
                # Large editable transcripts must remain cancellable while the SDK is starting or busy.
                threading.Thread(target=write, name="freehand-copilot-write", daemon=True).start()
                deadline = time.monotonic() + timeout
                while True:
                    if check:
                        check()
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise CopilotError("Copilot timed out; retry or check your connection.", 408)
                    try:
                        message = self.events.get(timeout=min(remaining, 0.1))
                    except queue.Empty:
                        continue
                    if not isinstance(message, dict):
                        raise CopilotError("The Copilot adapter sent an invalid response.")
                    if "error" in message:
                        raise CopilotError(str(message["error"]), int(message.get("status") or 400))
                    if "result" in message:
                        self.idle = threading.Timer(IDLE_SECONDS, self._idle_close)
                        self.idle.daemon = True
                        self.idle.start()
                        return message["result"]
                    if operation == "call":
                        deadline = time.monotonic() + timeout
                    if notify:
                        notify(message)
            except BaseException:
                self.close()
                raise

    def _idle_close(self) -> None:
        if self.lock.acquire(blocking=False):
            try:
                self.close()
            finally:
                self.lock.release()

    def close(self) -> None:
        if self.idle:
            self.idle.cancel()
        atexit.unregister(self.close)
        proc, self.process = self.process, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                osutil.kill_tree(proc)
            proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass
        for pipe in (proc.stdin, proc.stdout):
            if pipe:
                try:
                    pipe.close()
                except (OSError, ValueError):   # a request the stopped adapter never read cannot be flushed
                    pass


def invoke(operation: str, *, notify: Callable[[dict[str, Any]], Any] | None = None,
           timeout: float = 300, data: dict[str, Any] | None = None) -> Any:
    bridge = Bridge()
    try:
        result = bridge.request(operation, data, notify=notify, timeout=timeout)
        if operation in ("login", "status", "logout"):
            remember(result)
        return result
    finally:
        bridge.close()
