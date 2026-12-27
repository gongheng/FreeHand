"""Git path arguments must fit CreateProcessW even after quoting and adding literal pathspecs."""
from __future__ import annotations

import os
import subprocess

LIMIT = 32767 if os.name == 'nt' else None


class TooLong(ValueError):
    pass


def _units(argv: list[str]) -> int:
    # The trailing NUL for the full command, or the separator before one more argument.
    return len(subprocess.list2cmdline(argv).encode('utf-16-le', 'surrogatepass')) // 2 + 1


def batches(prefix: list[str], paths: list[str]) -> list[list[str]]:
    if LIMIT is None:
        return [paths[i:i + 200] for i in range(0, len(paths), 200)]
    available = LIMIT - _units(prefix)
    groups: list[list[str]] = []
    room = 0
    for path in paths:
        size = _units([path])
        if size > available:
            raise TooLong('A path is too long for Git on Windows. Shorten the working or session folder path.')
        if not groups or size > room or len(groups[-1]) >= 200:
            groups.append([])
            room = available
        groups[-1].append(path)
        room -= size
    return groups
