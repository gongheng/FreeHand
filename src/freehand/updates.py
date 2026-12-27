"""Newer releases: a daily check in the background and one line in the terminal that names `freehand update`.
Only the interactive terminal session calls this; headless runs never do."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import freehand
from freehand import __version__, cli, session
from freehand.runtime import auth

INDEX = f"https://pypi.org/pypi/{cli.DIST}/json"
DAY_S = 24 * 3600
MAX_VERSION_LENGTH = 128


def _version(text: Any) -> tuple[int, ...] | None:
    """A final release as numbers; None for anything else, which is then neither compared nor shown."""
    if not isinstance(text, str) or len(text) > MAX_VERSION_LENGTH:
        return None
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)+", text):
        return None
    parts = [int(part) for part in text.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _state() -> dict[str, Any]:
    """What the last check left: {"checked": time, "latest": version}."""
    try:
        data = json.loads((auth.home() / "update.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _checked_today(state: dict[str, Any]) -> bool:
    at = state.get("checked")
    return isinstance(at, (int, float)) and 0 <= time.time() - at < DAY_S


def _claim_check() -> bool:
    """Take today's check. One of several sessions gets it: the lock covers the look and the write."""
    with session._settings_lock():
        state = _state()
        if _checked_today(state):
            return False
        session._atomic_write_json(auth.home() / "update.json", {**state, "checked": time.time()})
        return True


def enabled() -> bool:
    """Not turned off by the person, and not a source checkout, which `freehand update` cannot upgrade."""
    return (session.load_settings().get("update_check") is not False
            and not os.environ.get("FREEHAND_NO_UPDATE_CHECK")
            and cli.update_command(Path(sys.prefix), Path(freehand.__file__)) is not None)


def newer() -> str | None:
    """The latest release the last check saw, when it is newer than this one."""
    latest = _state().get("latest")
    found, current = _version(latest), _version(__version__)
    return latest if found and current and found > current else None


def check_later() -> threading.Thread | None:
    """Ask for the latest release in the background, at most once a day. The next start shows what it finds."""
    if not enabled() or _checked_today(_state()):
        return None

    def work() -> None:
        try:
            if not _claim_check():
                return
            with urllib.request.urlopen(INDEX, timeout=10) as resp:
                latest = json.load(resp)["info"]["version"]
            if _version(latest):
                with session._settings_lock():
                    session._atomic_write_json(auth.home() / "update.json", {**_state(), "latest": latest})
        except Exception:  # noqa: BLE001  (offline, or an index that answers something else: the next day asks again)
            pass
    thread = threading.Thread(target=work, name="freehand-update-check", daemon=True)
    thread.start()
    return thread


def notice() -> str | None:
    """The line for the start of a session."""
    latest = newer()
    return f"Freehand {latest} is available: freehand update" if latest and enabled() else None
