"""Standard-library transport to the optional, out-of-process official Copilot SDK."""
from __future__ import annotations

import atexit
import importlib.util
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Callable

try:
    from . import auth
except ImportError:
    import auth

IDLE_SECONDS = 60
INSTALL = 'Install Copilot support with Python 3.11+: uv tool install --python 3.12 "freehand-ai[copilot]".'


class CopilotError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def available() -> bool:
    return bool(os.environ.get("FREEHAND_COPILOT_PYTHON")) or (
        sys.version_info >= (3, 11) and importlib.util.find_spec("copilot") is not None)


def cached_status() -> dict[str, Any]:
    try:
        data = json.loads((auth.home() / "copilot-status.json").read_text(encoding="utf-8"))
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
            raise CopilotError(INSTALL)
        env = dict(os.environ)
        # A Copilot connection must not silently become BYOK or a private HTTP proxy through ambient settings.
        for key in list(env):
            if key.startswith("COPILOT_PROVIDER") or key in ("GITHUB_COPILOT_API_TOKEN", "COPILOT_API_URL"):
                env.pop(key)
        python = env.get("FREEHAND_COPILOT_PYTHON") or sys.executable
        try:
            proc = subprocess.Popen([python, "-u", "-m", "freehand.copilot_bridge"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    text=True, encoding="utf-8", env=env, start_new_session=os.name != "nt")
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
                if os.name == "nt":
                    proc.kill()
                else:
                    os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass
        for pipe in (proc.stdin, proc.stdout):
            if pipe:
                pipe.close()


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
