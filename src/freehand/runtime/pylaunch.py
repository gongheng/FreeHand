"""How Freehand starts a Python helper of its own (a terminal, an MCP worker, the web server, the Copilot adapter).

`python -m module` puts the working directory first on sys.path, and these helpers run in the project folder: a
project that has a `freehand/` folder, or a file named like a standard module (`json.py`, `fcntl.py`), would then be
imported in place of Freehand's own code just by opening the project. The helper is started with `-c` instead, and
its first act is to drop that entry before anything else is imported. Standard library only: the runtime is also
copied on its own into task containers.
"""
from __future__ import annotations

import os
import sys

# `import sys` and `import runpy` resolve to the interpreter's own modules: sys is built in, and the working directory
# has been taken off sys.path before runpy is looked up.
BOOT = ("import sys\n"
        "if sys.path and sys.path[0] in ('', '.'):\n"
        "    del sys.path[0]\n"
        "module = sys.argv.pop(1)\n"
        "import runpy\n"
        "runpy.run_module(module, run_name='__main__', alter_sys=True)\n")


def module_command(module: str, *args: str, python: str | None = None) -> list[str]:
    """The command that runs *module* like `python -m module args`, without importing from the working directory."""
    return [python or sys.executable, "-c", BOOT, module, *args]


def child_env(env: dict[str, str] | None = None) -> dict[str, str]:
    """*env* (default: this process's) without PYTHONPATH entries that would be read relative to the project folder."""
    out = dict(os.environ if env is None else env)
    raw = out.get("PYTHONPATH")
    if raw is not None:
        kept = [p for p in raw.split(os.pathsep) if p and os.path.isabs(p)]
        if kept:
            out["PYTHONPATH"] = os.pathsep.join(kept)
        else:
            out.pop("PYTHONPATH")
    return out
