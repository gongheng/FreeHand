"""The person's workbench: files, Git, terminals and app management. No agent tools or context changes."""
from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from freehand import __version__, attachments, gitpaths, limits, safepath, session, workbench_state
from freehand.runtime import auth, osutil
from freehand.terminals import Terminal


class WorkbenchError(ValueError):
    def __init__(self, message: str, status: int = 400, *, code: str = "workbench") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def require(condition: Any, message: str, status: int = 400) -> None:
    if not condition:
        raise WorkbenchError(message, status)


def read_json(path: Path) -> dict:
    try:
        value = json.loads(osutil.read_text(path))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def inside(root: Path, raw: str = ".", exists: bool = True) -> Path:
    require(isinstance(raw, str) and not any(ord(c) < 32 for c in raw), "Invalid path.")
    root = root.resolve()
    path = (root / raw).resolve()
    require(path == root or root in path.parents, "That path is outside this working folder.", 403)
    require(not exists or path.exists(), "That path no longer exists.", 404)
    return path


def inventory(root: Path) -> tuple[int, int, bool]:
    size = count = 0
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not (Path(folder) / d).is_symlink()]
        for name in files:
            path = Path(folder) / name
            if path.is_symlink():
                continue
            try:
                size += path.stat().st_size
                count += 1
            except OSError:
                pass
            if count >= 200_000:
                return size, count, True
    return size, count, False


def all_records(trash: bool = False) -> list[dict]:
    root = auth.home() / ("trash" if trash else "sessions")
    return [{**session.info(p), "id": p.name, "trash": trash} for p in root.glob("*")
            if p.is_dir() and not p.is_symlink() and (p / "session.json").is_file()]


def windows_editor_command(editor: str, path: Path, line: int | None = None) -> list[str] | str:
    """How to start an editor's command on Windows, where it is a .cmd file (code.cmd) that cmd.exe runs. cmd.exe reads
    & | < > ^ in an unquoted argument as its own syntax, so the path is always quoted; a quote cannot occur in a
    Windows file name, and % (which is expanded even inside quotes) is refused."""
    program = shutil.which(editor)
    if not program:
        raise WorkbenchError(f"The {editor} command was not found. Add it to PATH and restart Freehand.", 409)
    goto = line is not None and editor != "zed"
    target = f"{path}:{max(1, line)}" if goto else str(path)
    if not program.lower().endswith((".cmd", ".bat")):
        return [program, "--goto", target] if goto else [program, target]
    if "%" in str(path) or '"' in str(path):
        raise WorkbenchError("This name cannot be passed to the editor on Windows. Use Copy path instead.", 415)
    flag = " --goto" if goto else ""
    return f'"{program}"{flag} "{target}"'


def run(cwd: Path, args: list[str] | str, timeout: int = 20) -> str:
    try:
        result = subprocess.run(args, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True,
                                encoding="utf-8", errors="replace", timeout=timeout,
                                env={**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
                                     "GIT_LITERAL_PATHSPECS": "1", "GIT_TERMINAL_PROMPT": "0"})
    except subprocess.TimeoutExpired:
        raise WorkbenchError("The operation timed out. Check the terminal before trying it again.", 409) from None
    except OSError:
        name = args[0] if isinstance(args, list) else "the editor"
        raise WorkbenchError(f"Could not start {name}. Is it installed?", 409) from None
    require(result.returncode == 0, (result.stderr or result.stdout or "The operation failed.")[-4000:], 409)
    return result.stdout[:1_000_000]


GIT = [*session.GIT, "-c", "credential.interactive=false"]
# What reading a repository never needs, and what its own config could otherwise make a read start: hooks (a status
# that refreshes the index runs post-index-change), a signature check (log.showSignature runs gpg.program), an
# external diff. A refresh only reads, so it takes no optional lock and writes no index either.
READ_ONLY = ["--no-optional-locks", "-c", f"core.hooksPath={os.devnull}", "-c", "log.showSignature=false"]


def git(cwd: Path, *args: str, timeout: int = 20) -> str:
    """Git for what the person asked for (commit, push, merge...): their hooks, signing and credentials apply."""
    return run(cwd, [*GIT, *args], timeout)


def filters(cwd: Path) -> list[str]:
    """The content filters Git is configured with here (`filter.<name>.clean/smudge/process`), from any config file."""
    try:
        out = subprocess.run([*GIT, "config", "-z", "--includes", "--get-regexp", r"^filter\."], cwd=cwd,
                             stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                             timeout=5, env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
    except (OSError, subprocess.SubprocessError):
        return []
    names = set()
    for entry in out.stdout.split("\0"):
        key = entry.split("\n", 1)[0]
        if key.startswith("filter.") and key.count(".") >= 2:
            names.add(key[len("filter."):key.rindex(".")])
    return sorted(names)


def no_filters(names: list[str]) -> list[str]:
    return [arg for name in names for var, value in (("clean", ""), ("smudge", ""), ("process", ""),
                                                      ("required", "false"))
            for arg in ("-c", f"filter.{name}.{var}={value}")]


def read_git(cwd: Path, *args: str, timeout: int = 20, names: list[str] | None = None) -> str:
    """Git that only reads, for what the panels show by themselves (opening, switching, refreshing): no command the
    repository's config names is run. Content filters are turned off, so a file one of them would have to convert
    may look changed; git_status() marks such files as not checked rather than guess."""
    names = filters(cwd) if names is None else names
    return run(cwd, [*GIT, *READ_ONLY, *no_filters(names), *args], timeout)


def in_related_worktree(cwd: Path, path: Path) -> bool:
    """Allow a resolved reply file only in another live, registered worktree of cwd's repository."""
    def identity(folder: Path) -> tuple[Path, Path] | None:
        lines = git(folder, "rev-parse", "--show-toplevel", "--git-common-dir", timeout=2).splitlines()
        if len(lines) != 2 or not all(lines):
            return None
        return (folder / lines[0]).resolve(), (folder / lines[1]).resolve()

    try:
        listing = git(cwd, "worktree", "list", "--porcelain", "-z", timeout=2)
        # NUL framing preserves spaces, quotes and Unicode; truncated output must not grant access.
        if not listing.endswith("\0\0"):
            return False
        for block in listing.split("\0\0"):
            fields = dict(field.split(" ", 1) if " " in field else (field, "") for field in block.split("\0"))
            raw = fields.get("worktree")
            if not raw or "bare" in fields or "prunable" in fields:
                continue
            root = Path(raw).resolve()
            if root not in path.parents:
                continue
            source = identity(cwd)
            if not source or root == source[0]:
                continue
            # A stale registration or a replaced/symlinked directory is not an authorization.
            return identity(root) == (root, source[1])
    except (WorkbenchError, OSError, ValueError, RuntimeError):
        return False
    return False


def git_root(cwd: Path) -> Path:
    return Path(read_git(cwd, "rev-parse", "--show-toplevel", names=[]).strip()).resolve()


def git_entry(root: Path, raw: str) -> Path:
    """Git tracks the link at the selected path. Its target may be missing or outside the repository."""
    require(isinstance(raw, str) and not any(ord(c) < 32 for c in raw), "Invalid path.")
    path = root / raw
    require(path.is_relative_to(root) and ".." not in path.parts, "That path is outside this working folder.", 403)
    require(path == root or path.parent.resolve() == path.parent, "Git does not traverse symbolic links.", 403)
    return path


def status_rows(root: Path, names: list[str]) -> list[dict]:
    """`git status`, read only. Submodules are compared by the commit they are at, not by running a status in each
    (their own config is not read). A changed file whose attributes name a filter that was turned off is marked
    `unchecked`: it may not really have changed."""
    fields = read_git(root, "status", "--porcelain=v1", "-z", "--untracked-files=normal", "--ignore-submodules=dirty",
                      names=names).split("\0")
    rows = []
    while fields:
        row = fields.pop(0)
        if not row:
            continue
        old = fields.pop(0) if row[0] in "RC" or row[1] in "RC" else None
        rows.append({"index": row[0], "worktree": row[1], "path": row[3:], "from": old})
    if names and rows:
        wanted, filtered = set(names), set()
        paths = [r["path"] for r in rows]
        command = ["check-attr", "-z", "filter", "--"]
        try:
            groups = gitpaths.batches([*GIT, *READ_ONLY, *no_filters(names), *command], paths)
        except gitpaths.TooLong as exc:
            raise WorkbenchError(str(exc), 409) from None
        for group in groups:
            out = read_git(root, *command, *group, names=names).split("\0")
            filtered |= {out[j] for j in range(0, len(out) - 2, 3) if out[j + 2] in wanted}
        for r in rows:
            r["unchecked"] = r["path"] in filtered and r["worktree"] not in "?D"
    return rows


def push_target(root: Path, branch: str, names: list[str] | None = None) -> tuple[str, str] | None:
    """(remote, remote ref) a push of *branch* that has an upstream goes to: the remote Git pushes to
    (branch.<name>.pushRemote, remote.pushDefault, else its upstream's remote), and there the branch it tracks
    when that is the upstream's remote, else the same name. Freehand pushes exactly this one refspec, so it is also
    what the person is shown before confirming. None without an upstream."""
    if not branch or branch.startswith("-"):
        return None

    def config(key: str) -> str:
        try:
            return read_git(root, "config", "--get", key, names=[]).strip()
        except WorkbenchError:
            return ""

    upstream_remote = config(f"branch.{branch}.remote")
    if not upstream_remote or upstream_remote == ".":
        return None
    remote = config(f"branch.{branch}.pushRemote") or config("remote.pushDefault") or upstream_remote
    merge = config(f"branch.{branch}.merge")
    ref = merge if remote == upstream_remote and merge.startswith("refs/heads/") else f"refs/heads/{branch}"
    return remote, ref


def git_status(cwd: Path) -> dict:
    root = git_root(cwd)
    names = filters(root)
    rows = status_rows(root, names)

    def read(*args: str) -> str:
        return read_git(root, *args, names=[])        # refs and history only: no file contents are converted

    branch = read("branch", "--show-current").strip()
    branches = read("for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()
    worktrees = []
    for block in read("worktree", "list", "--porcelain").strip().split("\n\n"):
        entry = dict(line.partition(" ")[::2] for line in block.splitlines())
        if entry.get("worktree"):
            worktrees.append(entry)
    log = read("log", "-30", "--format=%h%x09%an%x09%ar%x09%s") if branches else ""
    upstream, ahead, behind = "", 0, 0
    try:
        upstream = read("rev-parse", "--abbrev-ref", "@{upstream}").strip()
        ahead, behind = map(int, read("rev-list", "--left-right", "--count", "HEAD...@{upstream}").split())
    except WorkbenchError:
        pass
    target = push_target(root, branch, names) if upstream else None
    return {"root": str(root), "branch": branch, "branches": branches, "files": rows, "log": log,
            "upstream": upstream, "ahead": ahead, "behind": behind, "worktrees": worktrees,
            "push_to": f"{target[0]}/{target[1][len('refs/heads/'):]}" if target else "",
            "remotes": read("remote").splitlines(), "stashes": read("stash", "list").splitlines()}


def endpoint(value: Any) -> str:
    require(isinstance(value, str), "An endpoint must be a URL.")
    try:
        parsed = urlsplit(value)
        require(parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username
                and not parsed.password and not parsed.query and not parsed.fragment,
                "Use an http(s) endpoint without credentials, query parameters or fragments.")
        require(parsed.scheme == "https" or parsed.hostname in ("127.0.0.1", "localhost", "::1"),
                "Remote endpoints must use HTTPS. HTTP is allowed only on loopback.")
    except ValueError:
        raise WorkbenchError("Invalid endpoint URL.") from None
    return value.rstrip("/")


def parse_mcp(command: str, pairs: str) -> tuple[list[str], dict[str, str]]:
    try:
        argv, entries = osutil.split_command(command), osutil.split_command(pairs)
    except ValueError as exc:
        raise WorkbenchError(f"Check the quotes: {exc}") from None
    require(all("=" in item and item.split("=", 1)[0] for item in entries), "Use NAME=VALUE for each entry.")
    return argv, dict(item.split("=", 1) for item in entries)


def scripts(project: str | None) -> list[dict]:
    """The person's own commands for a project (Run in the header), from their config.json, never from the
    repository: opening a folder runs nothing from it."""
    saved = session.load_settings().get("project_scripts")
    items = saved.get(project) if project and isinstance(saved, dict) else None
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def save_scripts(project: str, items: Any) -> list[dict]:
    require(isinstance(items, list) and len(items) <= 30, "Save up to 30 scripts.")
    clean = []
    for item in items:
        require(isinstance(item, dict), "Invalid script.")
        name, command = str(item.get("name") or "").strip(), str(item.get("command") or "").strip()
        require(name and command and len(name) <= 60 and len(command) <= 4000 and "\n" not in command,
                "Each script needs a name (up to 60 characters) and one command line.")
        clean.append({"name": name, "command": command, "setup": bool(item.get("setup"))})
    saved = session.load_settings().get("project_scripts")
    saved = dict(saved) if isinstance(saved, dict) else {}
    if clean:
        saved[project] = clean
    else:
        saved.pop(project, None)
    session.save_setting("project_scripts", saved)
    return clean


ADVANCED = {"provider", "model", "api_base", "api_key_env", "auth", "reasoning_effort", "gateway",
            "request_extra", "bash_timeout_s", "retry_budget_s", "shell_environment_policy", "request_max_retries",
            "stream_max_retries", "unbounded_connection_retries", "stream_idle_timeout_ms", "compaction",
            "context_window", "max_output_tokens", "image_max_bytes", "model_options", "service_tier"}


def validate_advanced(values: dict) -> None:
    for key, value in values.items():
        if value is None:
            continue
        if key == "compaction":
            from freehand.runtime.compaction import validate
            validate(value)
        elif key == "api_base":
            endpoint(value)
        elif key == "gateway":
            require(isinstance(value, dict)
                    and set(value) <= {"api_base", "api_key_env", "accounts", "anthropic_api_base"},
                    "Gateway uses api_base, api_key_env, accounts and optional anthropic_api_base.")
            endpoint(value.get("api_base"))
            if "anthropic_api_base" in value:
                endpoint(value["anthropic_api_base"])
            accounts = value.get("accounts", {})
            require(isinstance(accounts, dict) and len(accounts) <= 100
                    and all(isinstance(k, str) and isinstance(v, str) for k, v in accounts.items()),
                    "Gateway accounts must map model prefixes to account names.")
            key_env = value.get("api_key_env", "OPENAI_API_KEY")
            require(isinstance(key_env, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key_env),
                    "Choose the environment variable containing the gateway key.")
        elif key == "provider":
            from freehand.runtime import providers
            require(value in providers.PROVIDERS, "Unknown provider.")
        elif key == "auth":
            require(value in ("auto", "chatgpt", "api_key", "google", "none"), "Unknown authentication method.")
        elif key == "api_key_env":
            require(isinstance(value, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value),
                    "Choose the environment variable containing the API key.")
        elif key == "service_tier":
            require(isinstance(value, str) and 0 < len(value) <= 100 and not any(c.isspace() for c in value),
                    "Service tier must be a nonempty name, or null to leave it unspecified.")
        elif key in ("context_window", "max_output_tokens"):
            require(type(value) is int and 1 <= value <= 100_000_000, f"Invalid {key} token limit.")
        elif key == "image_max_bytes":
            require(type(value) is int and attachments.OUTPUT_MIN <= value <= attachments.OUTPUT_MAX,
                    "Invalid image byte limit.")
        elif key == "model_options":
            require(isinstance(value, dict) and len(value) <= 200, "Model options must be an object of model IDs.")
            allowed = {"context_window", "max_output_tokens", "image_max_bytes", "reasoning_effort",
                       "request_extra", "service_tier"}
            for model, options in value.items():
                require(isinstance(model, str) and 0 < len(model) <= 1000 and isinstance(options, dict)
                        and set(options) <= allowed, "Invalid model options.")
                validate_advanced(options)
        elif key in ("request_extra", "shell_environment_policy"):
            require(isinstance(value, dict), f"{key} must be a JSON object.")
        elif key in ("bash_timeout_s", "retry_budget_s"):
            require(type(value) in (int, float) and 1 <= value <= 86400, f"{key} must be 1–86400 seconds.")
        elif key in ("request_max_retries", "stream_max_retries"):
            require(type(value) is int and 0 <= value <= 100, f"{key} must be 0–100 retries.")
        elif key == "stream_idle_timeout_ms":
            require(type(value) is int and 1 <= value <= 86400000, f"{key} must be 1–86400000 milliseconds.")
        elif key == "unbounded_connection_retries":
            require(type(value) is bool, f"{key} must be true or false.")
        else:
            require(isinstance(value, str) and len(value) <= 1000, f"Invalid {key}.")


def locked(path: Path) -> bool:
    try:
        with session.session_lock_path(path).open("r") as stream:
            try:
                osutil.lock(stream, exclusive=False, blocking=False)
                osutil.unlock(stream)
            except BlockingIOError:
                return True
    except OSError:
        pass
    return False


class Workbench:
    def __init__(self, hub: Any) -> None:
        self.hub = hub
        auth.home().mkdir(parents=True, exist_ok=True, mode=0o700)
        self.started = time.time()
        self.terminals: dict[str, Terminal] = {}
        self.lock = threading.RLock()

    def context(self, data: dict) -> tuple[Any, Path]:
        sid = data.get("session")
        require(isinstance(sid, str) and sid, "Open or create a conversation first.", 409)
        c = self.hub.controller(sid)
        cwd = Path(c.agent.cfg.get("workdir") or c.cwd).resolve()
        require(cwd.is_dir(),
          "The working folder is missing. Restore it or start a conversation in another folder.", 409)
        return c, cwd

    def place(self, data: dict) -> tuple[Any, Path, str | None]:
        """A conversation's folder and project, or, before there is a conversation, a project of the sidebar."""
        if data.get("session"):
            c, cwd = self.context(data)
            return c, cwd, session.project_path(session.info(c.dir))
        raw = data.get("folder")
        require(isinstance(raw, str) and raw, "Choose a project first.", 409)
        folder = Path(raw).expanduser().resolve()
        listed = {str(Path(p["path"]).resolve()) for p in self.hub.projects(self.hub.cwd, limit=10**6)}
        require(str(folder) in listed and folder.is_dir(), "That folder is not a project of the sidebar.", 404)
        return None, folder, str(folder)

    def idle_folder(self, cwd: Path, terminals: bool = False) -> None:
        if terminals:
            require(not any(Path(t.cwd) == cwd.resolve() and t.process.poll() is None
                            for t in list(self.terminals.values())),
                    "Close terminals in this working folder before moving or removing it.", 409)
        for c in list(self.hub.controllers.values()):
            if Path(c.agent.cfg.get("workdir") or c.cwd).resolve() == cwd.resolve():
                c.idle()
        for record in all_records():
            if Path(record.get("cwd") or "/").resolve() == cwd.resolve():
                require(not locked(record["path"]), "A session is working in this folder.", 409)

    def get(self, action: str, data: dict) -> dict:
        if action == "connections":
            from freehand import connections
            return connections.overview()
        if action == "state":
            return workbench_state.read()
        if action == "health":
            return {"version": __version__, "pid": os.getpid(), "started": self.started,
                    "busy": self.hub.busy(), "build": self.hub.build, "home": str(auth.home()),
                    "git": bool(shutil.which("git")), "disk_free": shutil.disk_usage(auth.home()).free,
                    "ui_bytes": workbench_state.size(), "terminals": len(self.terminals),
                    "config_ok": self.config_problem() is None, "config_error": self.config_problem()}
        if action == "trash":
            return {"items": [{"id": s["id"], "title": s.get("title"), "cwd": s.get("cwd"),
                               "updated": s.get("updated")} for s in all_records(True)]}
        if action == "workspaces":
            records = all_records() + all_records(True)
            rows = []
            for path in sorted((auth.home() / "workspaces").glob("*")):
                if not path.is_dir() or path.is_symlink():
                    continue
                size, count, cut = inventory(path)
                owners = [{"id": s["id"], "title": s.get("title"), "trash": s["trash"]} for s in records
                          if Path(s.get("cwd") or "/").resolve() == path.resolve()]
                rows.append({"id": path.name, "path": str(path), "bytes": size, "files": count,
                             "partial": cut, "owners": owners})
            return {"items": rows, "free": shutil.disk_usage(auth.home()).free}
        if action in ("usage", "tasks"):
            from freehand import ui                 # here, not at the top: ui is heavy and imports half the package
            rows = []
            seen = json.loads(workbench_state.read().get("freehand.seen", "{}"))
            for s in self.hub.listed_sessions():
                row = self.hub.row(s)
                meta = s.get("meta") or {}
                row["busy"] = row["busy"] or locked(s["path"])
                ended = read_json(s["path"] / ".state" / "workbench.json")
                outcome = ended.get("outcome")
                state = outcome or meta.get("status", "")
                if not row["busy"] and meta.get("status") == "running":
                    state = "interrupted"
                config = read_json(s["path"] / "config.json")
                service = ui.service_text(config, str(meta.get("auth") or ""))
                row.update({"updated": s["updated"], "cost": meta.get("cost_usd", 0),
                            "cost_known": meta.get("cost_known", True), "model": config.get("model", ""),
                            # a plan is not billed by the token: its cost is what the same use would cost by key
                            "service": service, "plan": service in ui.PLAN_SERVICES,
                            "input": meta.get("input_tokens", 0), "output": meta.get("output_tokens", 0),
                            "status": state, "seen": seen.get(s["id"], 0),
                            "summary": str(ended.get("summary") or "") if outcome == state else ""})
                c = self.hub.controllers.get(s["id"])
                if row["busy"]:                         # for Activity: since when, and what it is at now
                    live = (c.agent.meta if c else None) or meta
                    row.update({"since": (c and (c.asked_at or c.elsewhere_since)) or s.get("asked") or s["updated"],
                                "doing": c.doing if c and c.busy else None,
                                "steps": live.get("model_calls", 0), "commands": live.get("bash_calls", 0)})
                rows.append(row)
            return {"items": rows,
              "note": "Local session estimates, not a provider bill or remaining subscription quota."}
        if action == "limits":
            rows = []
            for cred in self.hub.credentials():      # a service nothing can report on has no row: none is made up
                found = limits.read(cred["id"], data.get("fresh") == "1") if cred["present"] else None
                if found:
                    rows.append({"id": cred["id"], "name": cred["name"], **found})
            return {"items": rows}
        if action == "model-metadata":
            model = data.get("model", "")
            require(isinstance(model, str) and len(model) <= 500, "Invalid model ID.")
            return {"model": model, "metadata": session.model_metadata(model)}
        if action == "advanced":
            settings = session.read_settings()
            # Arbitrary request bodies may contain credentials. Only the routing/knob allowlist is returned.
            return {"values": {k: v for k, v in settings.items() if k in ADVANCED},
                    "defaults": {"models": session.DEFAULT_MODELS,
                                 "reasoning_effort": session.DEFAULT_CONFIG["reasoning_effort"]},
                    "providers": ["openai-responses", "openai-chat", "anthropic", "copilot"]}
        if action == "skills":
            root = auth.home() / "skills"
            rows = []
            for path in sorted(root.glob("*/SKILL.md")):
                if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > 1_000_000:
                    continue
                rows.append({"name": path.parent.name, "text": path.read_text(encoding="utf-8"), "path": str(path)})
            return {"items": rows}
        if action in ("git-summary", "scripts"):
            _, cwd, project = self.place(data)
            if action == "scripts":
                return {"items": scripts(project), "project": project}
            from freehand import gitflow
            return gitflow.summary(cwd, pr=data.get("pr") != "0")
        c, cwd = self.context(data)
        if action == "files":
            base = c.dir if data.get("root") == "session" else cwd
            folder = inside(base, data.get("path") or ".")
            require(folder.is_dir(), "Select a directory.")
            rows = []
            for path in sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                if len(rows) >= 2000:
                    break
                if path.name == ".git" or not (path.resolve() == base or base in path.resolve().parents):
                    continue
                try:
                    stat = path.stat()
                    rows.append({"name": path.name, "path": str(path), "directory": path.is_dir(),
                                 "bytes": stat.st_size, "modified": stat.st_mtime, "symlink": path.is_symlink()})
                except OSError:
                    pass
            return {"root": str(base), "folder": str(folder), "items": rows, "cut": len(rows) == 2000}
        if action == "git":
            try:
                return git_status(cwd)
            except WorkbenchError:
                # A folder outside any repository is an ordinary place to talk: the page says so, where Git's own
                # "fatal: not a git repository" read as something broken that trying again might mend.
                if not shutil.which(session.GIT[0]) or session.git_root(cwd) is not None:
                    raise
                return {"repo": False}
        if action == "git-commit":
            revision = data.get("commit", "")
            require(isinstance(revision, str) and re.fullmatch(r"[a-fA-F0-9]{4,64}", revision), "Invalid commit ID.")
            patch = read_git(git_root(cwd), "show", "--no-ext-diff", "--no-textconv", "--no-color", revision, "--")
            return {"patch": patch[:400_000], "cut": len(patch) > 400_000}
        if action == "git-diff":
            root = git_root(cwd)
            file = git_entry(root, data.get("path") or ".")
            path = str(file.relative_to(root))
            staged = data.get("staged") == "1"
            if data.get("untracked") == "1" and file.is_symlink():
                patch = "+" + os.readlink(file)
            elif data.get("untracked") == "1":
                require(file.exists(), "That path no longer exists.", 404)
                require(file.is_file() and file.stat().st_size <= 1_000_000,
                  "This file is too large to show as a diff.")
                try:
                    patch = "\n".join("+" + line for line in file.read_text(encoding="utf-8").splitlines())
                except UnicodeError:
                    patch = "Binary file. Open the file preview instead."
            else:
                patch = read_git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-color",
                                 "--ignore-submodules=dirty", *(["--cached"] if staged else []), "--", path)
            return {"patch": patch[:400_000], "cut": len(patch) > 400_000, "path": path}
        if action == "terminals":
            return {"items": [t.read(int(data.get("after") or 0)) for t in self.terminals.values()
                              if t.owner == c.dir.name and (not data.get("id") or data["id"] == t.id)]}
        if action == "csv":
            path = inside(cwd, data.get("path", ""))
            require(path.is_file() and path.stat().st_size <= 2_000_000, "CSV preview is limited to 2 MB.")
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeError:
                raise WorkbenchError("CSV must be UTF-8 encoded.") from None
            delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
            rows = []
            for row in csv.reader(io.StringIO(text), delimiter=delimiter):
                rows.append(row[:100])
                if len(rows) > 1000:
                    break
            return {"rows": rows[:1000], "cut": len(rows) > 1000, "path": str(path)}
        raise WorkbenchError("Not found.", 404)

    @staticmethod
    def config_problem() -> str | None:
        try:
            session.read_settings()
        except session.SettingsError as exc:
            return str(exc)
        return None

    def post(self, action: str, data: dict) -> dict:
        if action in ("state", "endpoint-key", "advanced", "connection", "connection-models", "limits-install"):
            return self._post(action, data)
        with self.lock:
            return self._post(action, data)

    def _post(self, action: str, data: dict) -> dict:
        if action in ("connection", "connection-models"):
            from freehand import connections
            if action == "connection-models":
                return connections.models(data, self.hub.cwd)
            return connections.mutate(data)
        if action == "limits-install":           # minutes of npm: not under the lock the other actions share
            require(data.get("confirm") is True, "Confirm the installation first.")
            return limits.install(str(data.get("service") or ""))
        if action == "state":
            result = workbench_state.patch(data.get("changes"), data.get("client", ""), data.get("seq", 0))
            # A failed save must leave the follow-up available on the next open.
            receipts = data.get("returns")
            if isinstance(receipts, dict):
                for return_id, sid in receipts.items():
                    controller = self.hub.controllers.get(sid) if isinstance(sid, str) else None
                    if controller is not None:
                        with controller.lock:
                            controller.pending_returns.pop(return_id, None)
            return result
        if action == "restore":
            name = data.get("id")
            require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", name), "Invalid trash entry.")
            source = inside(auth.home() / "trash", name)
            require(source.is_dir() and (source / "session.json").is_file(), "Not a session.")
            target = session.sessions_dir() / name
            require(not target.exists(), "A session already has this name; nothing was overwritten.", 409)
            shutil.move(str(source), str(target))
            return {"id": name}
        if action == "cleanup":
            root = auth.home() / "workspaces"
            path = inside(root, data.get("id", ""))
            require(path.parent == root.resolve() and path.is_dir(), "Select a workspace.")
            require(data.get("confirm") == path.name, "Type the workspace ID to confirm removal.")
            refs = [s for s in all_records() + all_records(True)
                    if Path(s.get("cwd") or "/").resolve() == path.resolve()]
            require(not refs,
              "This workspace is still owned by sessions (including Trash). Restore or remove them first.",
                    409)
            self.idle_folder(path, terminals=True)
            # By its own name under the folder, not the resolved path: a link there is removed, never followed.
            safepath.remove(root, root / path.name)
            return {"ok": True}
        if action == "purge":
            name = data.get("id")
            require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", name), "Invalid trash entry.")
            require(data.get("confirm") == name, "Type the session ID to permanently delete it.")
            path = inside(auth.home() / "trash", name)
            require((path / "session.json").is_file(), "Not a session.")
            trash = auth.home() / "trash"
            require(not (trash / name).is_symlink(), "Not a session.")
            safepath.remove(trash, trash / name)
            return {"ok": True}
        if action == "endpoint-key":
            name, key = data.get("name"), data.get("key")
            require(isinstance(name, str) and re.fullmatch(r"[A-Z_][A-Z0-9_]{0,100}", name),
                    "Use an uppercase environment-variable name, such as CUSTOM_API_KEY.")
            require(key is None or isinstance(key, str) and 0 < len(key.strip()) <= 20000, "Invalid API key.")
            auth.Store().set_api_key(name, key.strip() if key else None)
            return {"ok": True}
        if action == "advanced":
            values = data.get("values")
            require(isinstance(values, dict) and not (set(values) - ADVANCED), "Unknown advanced setting.")
            require(len(json.dumps(values)) <= 100_000, "Settings are too large.")
            validate_advanced(values)
            with session._settings_lock():
                settings = session.read_settings()
                for key, value in values.items():
                    if value is None:
                        settings.pop(key, None)
                    else:
                        settings[key] = value
                session.sync_connection(settings)
                session.write_settings(settings)
            return {"ok": True}
        if action == "skill":
            name = data.get("name", "")
            require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}", name),
                    "Use letters, numbers, dots, underscores or dashes for the skill name.")
            root = auth.home() / "skills"
            path = inside(root, name, exists=False)
            require(path.parent == root.resolve() and not path.is_symlink(), "Invalid skill folder.")
            target = path / "SKILL.md"
            require(not target.is_symlink(), "A linked skill cannot be edited here.")
            if data.get("remove"):
                require(data.get("confirm") is True, "Confirm removal.")
                target.unlink()
            else:
                text = data.get("text")
                require(isinstance(text, str) and 0 < len(text.encode()) <= 1_000_000,
                  "Skill text is empty or too large.")
                require(not target.exists() or data.get("replace") is True,
                  "This skill exists. Confirm replacement.", 409)
                path.mkdir(parents=True, exist_ok=True)
                temp = path / ".SKILL.md.tmp"
                temp.write_text(text, encoding="utf-8")
                os.replace(temp, target)
            return {"ok": True}
        if action == "repair-config":
            require(data.get("confirm") is True and self.config_problem(), "Only an invalid config can be reset here.")
            path = session.settings_path()
            backup = path.with_name(f"config.recovery-{time.time_ns()}.json")
            path.rename(backup)
            session.write_settings({})
            return {"backup": str(backup)}
        if action == "scripts":
            _, _, project = self.place(data)
            require(project, "Project scripts belong to a project; this conversation has none.", 409)
            return {"items": save_scripts(project, data.get("items"))}
        c, cwd = self.context(data)
        if action == "terminal":
            operation = data.get("action")
            if operation == "start":
                require(len(self.terminals) < 12,
                        "Close a terminal before opening another (maximum 12).", 409)
                command, name = data.get("command"), data.get("name")
                require(command is None or (isinstance(command, str) and len(command) <= 4000),
                        "A script is one command line of up to 4000 characters.")
                term = Terminal(cwd, c.dir.name)
                term.name = str(name)[:60] if isinstance(name, str) else ""
                self.terminals[term.id] = term
                if command:
                    term.write(command.strip() + "\r")
                return term.read()
            term = self.terminals.get(data.get("id"))
            require(term and term.owner == c.dir.name, "No such terminal in this session.", 404)
            if operation == "input":
                require(isinstance(data.get("text"), str), "Terminal input must be text.")
                term.write(data["text"])
            elif operation == "resize":
                term.resize(int(data.get("rows", 30)), int(data.get("cols", 100)))
            elif operation == "close":
                term.close()
                self.terminals.pop(term.id)
            else:
                raise WorkbenchError("Unknown terminal operation.")
            return {"ok": True}
        if action == "open-folder":
            if osutil.WINDOWS:
                try:
                    os.startfile(str(cwd))
                except OSError:
                    raise WorkbenchError("Windows could not open this folder. Use Copy path instead.", 409) from None
            else:
                run(cwd, ["/usr/bin/open" if sys.platform == "darwin" else "xdg-open", str(cwd)])
            return {"ok": True}
        if action == "editor":
            editor = data.get("editor") or "code"
            require(editor in ("code", "cursor", "windsurf", "zed"), "Choose a supported editor.")
            target = inside(cwd, data.get("path") or ".")
            line = int(data.get("line") or 1)
            args: list[str] | str = [editor, str(target)]
            if osutil.WINDOWS:
                args = windows_editor_command(editor, target, line if target.is_file() else None)
            elif target.is_file() and editor != "zed":
                args = [editor, "--goto", f"{target}:{max(1, line)}"]
            run(cwd, args)
            return {"ok": True}
        if action in ("save-as", "promote"):
            self.idle_folder(cwd)
            source = inside(cwd, data.get("path") or ".")
            raw = data.get("destination")
            require(isinstance(raw, str) and (raw.startswith("~") or os.path.isabs(raw)),     # C:\... on Windows
                    "Choose an absolute destination path.")
            target = Path(raw).expanduser().resolve()
            require(not target.exists(),
              "The destination already exists. Choose a new name; nothing was overwritten.", 409)
            require(target.parent.is_dir(), "The destination's parent folder does not exist.")
            require(target != source and source not in target.parents, "Choose a destination outside the source.")
            if action == "promote":
                require(session.project_path(session.info(c.dir)) is None,
                  "Only No project workspaces can be moved here.")
                require(source == cwd, "Move the whole workspace, not a subdirectory.")
            if action == "promote" and data.get("move"):
                self.idle_folder(cwd, terminals=True)
                require(data.get("confirm") is True, "Confirm moving the files; the old conversation stays in place.")
                refs = [s for s in all_records() + all_records(True)
                        if Path(s.get("cwd") or "/").resolve() == cwd]
                require(len(refs) == 1, "This workspace is shared with another conversation or Trash entry. "
                        "Copy it instead, so the other conversation keeps its files.", 409)
                require(not (cwd / ".git").is_file(), "This is a linked worktree. Manage its location in Git instead.")
                shutil.move(str(cwd), str(target))
                cwd.mkdir(parents=True, exist_ok=True)
                self.hub.list_project(str(target), True)
                return {"path": str(target), "needs_trust": True, "original_kept": False}
            # Never follow links out of the selected tree while exporting an artifact.
            if source.is_dir():
                shutil.copytree(source, target, symlinks=True, ignore=shutil.ignore_patterns(".git"))
            else:
                shutil.copy2(source, target)
            if action == "promote":
                # Preserve the old working directory/context. The new project gets a fresh conversation.
                self.hub.list_project(str(target), True)
                return {"path": str(target), "needs_trust": True, "original_kept": True}
            return {"path": str(target)}
        if action == "git":
            self.idle_folder(cwd)
            root = git_root(cwd)
            operation = data.get("action")
            paths = data.get("paths") or []
            require(isinstance(paths, list) and all(isinstance(p, str) for p in paths), "Invalid paths.")
            paths = [str(git_entry(root, p).relative_to(root)) for p in paths]
            ref = str(data.get("branch") or "")
            if operation in ("stage", "unstage", "discard"):
                require(paths, "Select at least one file.")
                if operation == "stage":
                    out = git(root, "add", "--", *paths)
                elif operation == "unstage":
                    try:
                        git(root, "rev-parse", "--verify", "HEAD")
                        out = git(root, "restore", "--staged", "--", *paths)
                    except WorkbenchError:
                        out = git(root, "rm", "--cached", "--", *paths)
                else:
                    require(data.get("confirm") is True, "Confirm discarding these unstaged changes.")
                    out = git(root, "restore", "--worktree", "--", *paths)
            elif operation in ("commit-all", "commit-push", "push-auto", "create-pr", "merge-back"):
                from freehand import gitflow
                out = ""
                require(operation == "commit-all" or data.get("confirm") is True, "Confirm the push.")
                if operation in ("commit-all", "commit-push"):
                    out = gitflow.commit_all(root, data.get("message"))
                if operation in ("commit-push", "push-auto"):
                    out += gitflow.push(root, expect=data.get("expect"))
                if operation == "create-pr":
                    if isinstance(data.get("message"), str) and data["message"].strip():
                        out = gitflow.commit_all(root, data["message"])
                    return {**gitflow.create_pr(root, str(data.get("title") or ""), str(data.get("body") or ""),
                                                expect=data.get("expect")),
                            "commit": out}
                if operation == "merge-back":
                    return gitflow.merge_back(root)
                return {"output": out}
            elif operation == "commit":
                message = data.get("message")
                require(isinstance(message, str) and message.strip(), "Write a commit message.")
                out = git(root, "commit", "-m", message[:10000], timeout=120)
            elif operation in ("remote-add", "remote-remove"):
                name = data.get("name", "")
                require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name),
                        "Choose a valid remote name.")
                require(data.get("confirm") is True, "Confirm the remote configuration change.")
                if operation == "remote-add":
                    url = data.get("url", "")
                    require(isinstance(url, str) and (url.startswith("https://")
                            or re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+:[A-Za-z0-9_./-]+", url)),
                            "Use an HTTPS or user@host:repository Git URL.")
                    if url.startswith("https://"):
                        endpoint(url)
                    out = git(root, "remote", "add", name, url)
                else:
                    out = git(root, "remote", "remove", name)
            elif operation == "branch-delete":
                git(root, "check-ref-format", "--branch", ref)
                require(data.get("confirm") is True and not ref.startswith("-"), "Confirm deleting the merged branch.")
                out = git(root, "branch", "--delete", "--", ref)
            elif operation in ("fetch", "pull", "push"):
                require(data.get("confirm") is True, "Confirm the remote operation.")
                extra = ["--ff-only"] if operation == "pull" else []
                if operation == "push":
                    from freehand import gitflow
                    out = gitflow.push(root, upstream=data.get("upstream") or None, expect=data.get("expect"))
                else:
                    out = git(root, operation, *extra, timeout=120)
            elif operation in ("switch", "branch", "merge", "worktree-add"):
                git(root, "check-ref-format", "--branch", ref)
                require(not ref.startswith("-"), "Invalid branch.")
                if operation == "worktree-add":
                    parent = auth.home() / "worktrees"
                    parent.mkdir(parents=True, exist_ok=True)
                    target = parent / (re.sub(r"[^A-Za-z0-9_.-]", "-", ref)[:60] + "-" + str(time.time_ns()))
                    out = git(root, "worktree", "add", "-b", ref, str(target))
                    self.hub.list_project(str(target), True)
                    return {"output": out, "path": str(target)}
                out = git(root, *({"switch": ["switch", ref], "branch": ["switch", "-c", ref],
                                  "merge": ["merge", "--no-edit", ref]}[operation]), timeout=120)
            elif operation == "worktree-remove":
                raw = data.get("path")
                require(isinstance(raw, str), "Select a worktree.")
                target = Path(raw).resolve()
                worktrees = git_status(root)["worktrees"]
                require(any(Path(w["worktree"]).resolve() == target for w in worktrees), "Unknown worktree.")
                require(target != root, "Cannot remove the current worktree.")
                require(data.get("confirm") is True, "Confirm removing the clean worktree.")
                self.idle_folder(target, terminals=True)
                require(not any(Path(s.get("cwd") or "/").resolve() == target for s in all_records()),
                        "Move active conversations to Trash before removing their worktree.", 409)
                out = git(root, "worktree", "remove", "--", str(target))
            elif operation in ("stash", "stash-pop"):
                out = git(root, "stash", *(["push", "-u"] if operation == "stash" else ["pop"]))
            else:
                raise WorkbenchError("Unknown Git operation.")
            return {"output": out}
        raise WorkbenchError("Not found.", 404)

    def terminals_running(self) -> bool:
        return any(t.process.poll() is None for t in list(self.terminals.values()))

    def close(self) -> None:
        for term in list(self.terminals.values()):
            term.close()
