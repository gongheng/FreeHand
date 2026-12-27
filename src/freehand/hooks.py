"""Human-side lifecycle hooks, configured only in ~/.freehand/config.json (never from a repository).

Hooks let the person wire notifications, audit logs or policy checks without changing the model's tools or prompt:

    {"hooks": {
        "pre_bash":  [{"command": "~/.freehand/hooks/check.sh", "timeout_s": 10}],
        "post_bash": ["~/.freehand/hooks/log.sh"],
        "post_turn": ["~/.freehand/hooks/notify.sh"]
    }}

Each hook receives a JSON event object on stdin. A non-zero exit from `pre_bash` blocks the command and returns its
stderr (or stdout) to the model as the refusal reason; other hooks are observational and never fail a turn.
Freehand waits for the hook command itself; processes it starts in the background keep running after it exits.

The status-line command (`status_line` or `footer_command` in the same file) prints one line shown above the
terminal footer; the model never sees it.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from freehand import session
from freehand.runtime import osutil

EVENTS = ("on_session_start", "on_session_end", "pre_bash", "post_bash", "post_turn")
DEFAULT_TIMEOUT_S = 15.0
DEFAULT_FOOTER_TIMEOUT_S = 5.0
MAX_TIMEOUT_S = 120.0


def _clamp_timeout(raw: Any, default: float = DEFAULT_TIMEOUT_S, *, minimum: float = 1.0) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(value, MAX_TIMEOUT_S))


def configured(event: str) -> list[dict[str, Any]]:
    """Hook specs for *event* from user config.json: [{"command": str, "timeout_s": float}, ...]."""
    raw = session.load_settings().get("hooks")
    if not isinstance(raw, dict):
        return []
    entries = raw.get(event)
    if isinstance(entries, (str, dict)):
        entries = [entries]
    if not isinstance(entries, list):
        return []
    out: list[dict[str, Any]] = []
    for item in entries:
        if isinstance(item, str) and item.strip():
            out.append({"command": item.strip(), "timeout_s": DEFAULT_TIMEOUT_S})
        elif isinstance(item, dict) and isinstance(item.get("command"), str) and item["command"].strip():
            t = _clamp_timeout(item.get("timeout_s", DEFAULT_TIMEOUT_S), DEFAULT_TIMEOUT_S)
            out.append({"command": item["command"].strip(), "timeout_s": t})
    return out


def _command_spec(raw: Any) -> dict[str, Any] | None:
    """One user status-line command: {"command": str, "timeout_s": float, "refresh_s": float | None}."""
    if isinstance(raw, str) and raw.strip():
        return {"command": raw.strip(), "timeout_s": DEFAULT_FOOTER_TIMEOUT_S, "refresh_s": None}
    if not isinstance(raw, dict):
        return None
    command = raw.get("command")
    if not isinstance(command, str) or not command.strip():
        return None
    timeout_s = _clamp_timeout(raw.get("timeout_s", DEFAULT_FOOTER_TIMEOUT_S), DEFAULT_FOOTER_TIMEOUT_S, minimum=0.1)
    refresh_s: float | None = None
    if raw.get("refresh_s") is not None:
        try:
            val = float(raw["refresh_s"])
            if val > 0:
                refresh_s = max(1.0, val)
        except (TypeError, ValueError):
            refresh_s = None
    return {"command": command.strip(), "timeout_s": timeout_s, "refresh_s": refresh_s}


def status_line_command() -> dict[str, Any] | None:
    """User status-line command from config.json: the `status_line` object (issue #697), or `footer_command` (#27).

    `status_line` also has an older boolean meaning (the model-visible status note in a session's own config.json),
    which this ignores: only a string or an object with a `command` names a command."""
    raw = session.load_settings()
    spec = _command_spec(raw.get("status_line"))
    if spec is None:
        spec = _command_spec(raw.get("footer_command"))
    return spec


def _read_stream(stream: Any, *, strip: bool = True) -> str:
    """Read up to 64 KiB from a temporary file stream."""
    try:
        stream.seek(0)
        text = stream.read(64 * 1024).decode("utf-8", "replace")
        return text.strip() if strip else text
    except OSError:
        return ""


def _hook_reason(stderr: Any, stdout: Any) -> str:
    """The refusal reason from a non-zero hook: stderr if it has anything, else stdout (at most 64 KiB each)."""
    for stream in (stderr, stdout):
        text = _read_stream(stream, strip=True)
        if text:
            return text[:1000]
    return ""


def _run_shell_json(command: str, payload: dict[str, Any], timeout_s: float,
                    cwd: Path | None = None) -> tuple[int, str, str]:
    """Run *command* with *payload* JSON on stdin via temporary files so background children never stall EOF."""
    # Hooks and the personal footer must use the same shell as the session, not cmd.exe.
    env = None
    argv: str | list[str] = command
    if osutil.WINDOWS:
        bash = osutil.find_bash()
        if not bash:
            raise OSError(osutil.NO_BASH)
        env = dict(os.environ)
        argv = osutil.bash_argv(bash, command, env, login=False)
    body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    # Files, not pipes: run() waits for EOF on captured pipes, which a background process the hook started
    # keeps open long after the hook itself exited, so the hook would be waited on until its timeout.
    with tempfile.TemporaryFile() as stdin, \
            tempfile.TemporaryFile() as stdout, \
            tempfile.TemporaryFile() as stderr:
        stdin.write(body)
        stdin.seek(0)
        done = subprocess.run(
            argv, shell=not osutil.WINDOWS, env=env, stdin=stdin, stdout=stdout, stderr=stderr,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=timeout_s, cwd=str(cwd) if cwd and cwd.is_dir() else None,
        )
        return done.returncode, _read_stream(stdout, strip=False), _read_stream(stderr, strip=True)


def run_event(event: str, payload: dict[str, Any], cwd: Path | None = None, *, blocking: bool = False) -> str | None:
    """Run all configured hooks for *event*. When *blocking* is True, the first non-zero exit returns its reason."""
    specs = configured(event)
    if not specs:
        return None
    full_payload = {"event": event, **payload}
    for spec in specs:
        try:
            returncode, out, err = _run_shell_json(spec["command"], full_payload, spec["timeout_s"], cwd=cwd)
            reason = (err or out.strip())[:1000] if blocking and returncode != 0 else ""
        except subprocess.TimeoutExpired:
            if blocking:
                return f"hook timed out after {spec['timeout_s']:g}s"
            continue
        except OSError as exc:
            if blocking:
                return f"hook could not run ({exc})"
            continue
        if blocking and returncode != 0:
            return reason or f"hook exited with status {returncode}"
    return None


def run_status_line_command(spec: dict[str, Any], payload: dict[str, Any], cwd: Path | None = None) -> str | None:
    """Run the status-line command once and return its first stdout line on exit 0, else None.

    A non-zero exit, a timeout or empty output shows nothing and never fails a turn (issue #697)."""
    try:
        returncode, out, _ = _run_shell_json(spec["command"], payload, spec["timeout_s"], cwd=cwd)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if returncode != 0:
        return None
    # The first line only, as Claude Code and Copilot CLI status-line commands show it.
    first = out.replace("\r", "").split("\n", 1)[0]
    return first if first.strip() else None


class StatusLineCommand:
    """Run the user's status-line command asynchronously: never blocks typing, clears on failure, refreshes idle."""

    def __init__(self, payload_fn: Callable[[], dict[str, Any]], cwd: Path | None = None,
                 on_update: Callable[[], None] = lambda: None,
                 idle: Callable[[], bool] = lambda: True) -> None:
        self._payload_fn = payload_fn
        self._cwd = cwd
        self._on_update = on_update
        self._idle = idle
        self._lock = threading.Lock()
        self._cond = threading.Condition()
        self._line: str | None = None
        self._pending = False
        self._closed = False
        self._thread: threading.Thread | None = None

    def line(self) -> str | None:
        """Latest line produced by the command (safe to call while drawing)."""
        with self._lock:
            return self._line

    def trigger(self) -> None:
        """Schedule a background run (or wake the refresh worker) if a status-line command is configured."""
        spec = status_line_command()
        if spec is None:
            self._set(None)
            return
        with self._cond:
            if self._closed:
                return
            self._pending = True
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="freehand-status-line", daemon=True)
                self._thread.start()
            else:
                self._cond.notify_all()

    def close(self) -> None:
        """Stop any background refresh loop."""
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def _set(self, line: str | None) -> None:
        with self._lock:
            changed = line != self._line
            self._line = line
        if changed:
            self._on_update()

    def _run(self) -> None:
        while True:
            with self._cond:
                if self._closed:
                    self._thread = None
                    return
                self._pending = False
            spec = status_line_command()
            if spec is None:
                self._set(None)
                with self._cond:
                    if self._pending and not self._closed:
                        continue
                    self._thread = None
                    return
            try:
                payload = self._payload_fn()
            except Exception:  # noqa: BLE001 - a broken payload never fails a turn
                payload = {}
            self._set(run_status_line_command(spec, payload, cwd=self._cwd))
            if not self._wait_next(spec):
                return

    def _wait_next(self, spec: dict[str, Any]) -> bool:
        """Wait for the next trigger or refresh tick; True when a run should follow, False to stop the worker."""
        refresh_s = spec.get("refresh_s")
        deadline: float | None = None
        while True:
            with self._cond:
                if self._closed:
                    self._thread = None
                    return False
                if self._pending:
                    return True
                if refresh_s is None:
                    self._cond.wait()
                    continue
                now = time.monotonic()
                if deadline is None:
                    deadline = now + refresh_s
                remaining = deadline - now
                if remaining <= 0:
                    if self._idle():
                        return True
                    # a turn is running: the refresh tick waits for the session to be idle again
                    self._cond.wait(timeout=0.5)
                    continue
                self._cond.wait(timeout=min(remaining, 0.5))


def attach(agent: Any, session_dir: Path, cwd: Path) -> None:
    """Wire user hooks onto *agent* without making runtime/ depend on hooks.py."""
    sid = session_dir.name

    def pre_bash(command: str) -> str | None:
        return run_event("pre_bash", {"session": sid, "cwd": str(cwd), "command": command}, cwd=cwd, blocking=True)

    def post_bash(command: str, exit_code: int, duration_s: float) -> None:
        run_event("post_bash", {"session": sid, "cwd": str(cwd), "command": command, "exit_code": exit_code,
                                "duration_s": round(duration_s, 3)}, cwd=cwd, blocking=False)

    agent.pre_bash_hook = pre_bash
    agent.post_bash_hook = post_bash
    run_event("on_session_start", {"session": sid, "cwd": str(cwd)}, cwd=cwd, blocking=False)
