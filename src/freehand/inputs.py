"""What the person types: slash-command and @file completion, image paths in a message, and `!command`."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PureWindowsPath
from typing import Any, Iterable

from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.history import FileHistory

from freehand import attachments, session
from freehand.runtime import osutil
from freehand.runtime.agent import truncate_middle
from freehand.session import GIT

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", "dist", "build",
             ".tox", ".next", "target"}
MAX_FILES = 20000
# Written by tools, never by a person: left out of @ suggestions even where nothing ignores them (no .gitignore).
GENERATED = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|node_modules)/"
                       r"|\.py[co]$|\.DS_Store$")
# Unquoted, a path runs to the first space a shell would split it at. No-break spaces are not such a space: macOS
# names screenshots "Screenshot 2026-11-03 at 11.27.37\u202fAM.png", and a terminal escapes the plain spaces of a
# dragged-in file but not that one.
IMAGE_EXT_RE = re.compile(r"\.(?:png|jpe?g|gif|webp)", re.I)
_UNQUOTED_EXT_RE = re.compile(r"\.(?:png|jpe?g|gif|webp)(?=$|[\s,.;:)!?])", re.I)
_BARRIER_RE = re.compile(r"\n|(?<!\\)(?:['\"]|(?:(?!\u00a0|\u202f)\s))")
_WS_RE = re.compile(r"[^\S\u00a0\u202f]+")
_IMAGE_TRAILERS = frozenset(",.;:)!?")


def _iter_image_candidates(text: str) -> Iterable[tuple[str, bool]]:
    """Scan image paths in O(n) while keeping left-to-right quoted and unquoted matching exact."""
    if not IMAGE_EXT_RE.search(text):
        return
    n = len(text)
    pos = 0
    next_q = {"'": text.find("'"), '"': text.find('"')}
    next_ext = _UNQUOTED_EXT_RE.search(text)
    seg_start = seg_end = 0
    best: list[int] | None = None

    def advance_q(quote: str, at: int) -> int:
        q = next_q[quote]
        if q != -1 and q < at:
            q = text.find(quote, at)
            next_q[quote] = q
        return q

    def next_any_q(at: int, limit: int) -> int:
        q_pos = limit
        for quote in ("'", '"'):
            q = advance_q(quote, at)
            if q != -1 and q < q_pos:
                q_pos = q
        return q_pos

    while pos < n:
        ch = text[pos]
        if ch in ("'", '"'):
            close = advance_q(ch, pos + 1)
            if close - pos >= 6:
                ext = IMAGE_EXT_RE.search(text, max(pos + 2, close - 5), close)
                if ext and ext.end() == close:
                    yield text[pos + 1:close], False
                    pos = close + 1
                    continue
            pos += 1
            continue
        if ch.isspace() and ch not in "\u00a0\u202f":
            ws = _WS_RE.match(text, pos)
            pos = ws.end() if ws else pos + 1
            continue
        if next_ext is not None and next_ext.start() < pos:
            next_ext = _UNQUOTED_EXT_RE.search(text, pos)
        if next_ext is None:
            pos = next_any_q(pos, n)
            continue
        if pos >= seg_end:
            seg_start = pos
            barrier = _BARRIER_RE.search(text, pos)
            seg_end = barrier.start() if barrier else n
            best = None
        if next_ext.start() >= seg_end:
            pos = next_any_q(pos, seg_end)
            if pos == seg_end and pos < n and text[pos] not in ("'", '"'):
                pos += 1
            continue
        if best is None:
            # Inside a barrier-free segment, each unquoted step advances by 1 char or 2 chars (\x).
            # A reverse pass computes the rightmost reachable valid extension from every position once.
            best = [0] * (seg_end - seg_start + 1)
            for ext in IMAGE_EXT_RE.finditer(text, seg_start, seg_end):
                e = ext.end()
                if e == n or text[e].isspace() or text[e] in _IMAGE_TRAILERS:
                    best[ext.start() - seg_start] = e
            for i in range(seg_end - 1, seg_start - 1, -1):
                c = text[i]
                if c == "\\":
                    nxt = i + 2 if i + 1 < seg_end else -1
                elif c in ("'", '"') or (c.isspace() and c not in "\u00a0\u202f"):
                    nxt = -1
                else:
                    nxt = i + 1
                if nxt != -1 and best[nxt - seg_start] > best[i - seg_start]:
                    best[i - seg_start] = best[nxt - seg_start]
        nxt = (pos + 2 if pos + 1 < seg_end else -1) if ch == "\\" else pos + 1
        end = best[nxt - seg_start] if nxt != -1 else 0
        if end:
            yield text[pos:end], True
            pos = end
            continue
        pos += 1


def existing(raw: str, cwd: Path) -> Path | None:
    """The file *raw* names, relative to *cwd* unless absolute; a typed or copied screenshot name with a plain space
    before AM/PM also finds the file macOS wrote with a narrow no-break space there, and the other way round."""
    try:
        path = Path(raw).expanduser()
        path = path if path.is_absolute() else cwd / path
        if path.is_file():
            return path
        for a, b in ((" ", "\u202f"), ("\u202f", " ")):
            other = Path(re.sub(a + r"(?=[AP]M\.\w+$)", b, str(path)))
            if other != path and other.is_file():
                return other
    except (OSError, RuntimeError):  # Windows raises OSError on unreachable shares; expanduser raises RuntimeError
        pass
    return None


def _image_file(raw: str, cwd: Path, *, shell_escaped: bool) -> Path | None:
    """Try the literal filename first: backslashes may be part of a POSIX name or a Windows path separator."""
    path = existing(raw, cwd)
    if path is not None:
        return path
    if sys.platform == "win32" and re.match(r"^/[a-zA-Z]/", raw):
        return _image_file(raw[1] + ":" + raw[2:], cwd, shell_escaped=shell_escaped)
    if PureWindowsPath(raw).is_absolute():
        if sys.platform == "win32":
            # Typed as in Git Bash, with its spaces escaped; every other backslash is a separator here.
            return existing(raw.replace("\\ ", " "), cwd) if shell_escaped and "\\ " in raw else None
        # Terminal can paste Windows paths into WSL unchanged; wslpath knows the actual drive and UNC mounts.
        if sys.platform != "linux":
            return None
        try:
            out = subprocess.run(["wslpath", "-a", "-u", raw], capture_output=True, text=True, timeout=2)
        except (OSError, subprocess.SubprocessError):
            return None
        translated = out.stdout.rstrip("\r\n")
        if out.returncode == 0 and Path(translated).is_absolute():
            return existing(translated, cwd)
        return None
    if shell_escaped:
        unescaped = re.sub(r"\\(.)", r"\1", raw)
        if unescaped != raw:
            return existing(unescaped, cwd)
    return None


class FileIndex:
    """The project's files for @ completion: `git ls-files` (tracked and untracked, not ignored) in a repository,
    otherwise a walk that skips hidden and dependency directories. Refreshed on folder changes or after 15 seconds."""

    def __init__(self, root: Path, *, project: Path | None = None) -> None:
        self.root = root
        self.project = project
        self.roots: list[Path] = []
        self.files: list[str] = []
        self.dirs: list[str] = []
        self.search_names: dict[str, str] = {}
        self.loaded = 0.0

    def list(self) -> list[str]:
        roots = session.file_search_roots(self.root, self.project)
        if roots != self.roots or time.time() - self.loaded > 15:
            files, dirs = {}, {}
            for root in roots:
                prefix = "" if root == self.root else root.name + "/"
                for name in self._scan(root):
                    path = root / name
                    files.setdefault(path, (name if root == self.root else path.as_posix(), prefix + name))
                    # Only offer parents within this search root, even for an absolute path in an added folder.
                    for i in range(1, name.count("/") + 1):
                        parent = name.rsplit("/", i)[0]
                        folder = root / parent
                        shown = (parent if root == self.root else folder.as_posix()) + "/"
                        dirs.setdefault(folder, (shown, prefix + parent + "/"))
                if root != self.root:
                    dirs.setdefault(root, (root.as_posix().rstrip("/") + "/", prefix))
            self.files = [path for path, _ in files.values()]
            self.dirs = sorted(path for path, _ in dirs.values())
            self.search_names = dict([*files.values(), *dirs.values()])
            self.roots, self.loaded = roots, time.time()
        return self.files

    @staticmethod
    def _scan(root: Path) -> list[str]:
        try:
            # NUL delimiters preserve names that Git otherwise quotes, including tabs, quotes and backslashes.
            out = subprocess.run([*GIT, "ls-files", "-z", "-co", "--exclude-standard"],
                                 cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=5)
            if out.returncode == 0:
                return [f for f in out.stdout.split("\0") if f and not GENERATED.search(f)][:MAX_FILES]
        except (OSError, subprocess.SubprocessError):
            pass
        found: list[str] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            rel = os.path.relpath(dirpath, root).replace(os.sep, "/")      # as git lists them, on Windows too
            found += [p for p in (f if rel == "." else f"{rel}/{f}" for f in filenames) if not GENERATED.search(p)]
            if len(found) >= MAX_FILES:
                break
        return found[:MAX_FILES]

    def matches(self, query: str, limit: int = 30) -> list[str]:
        q = query.lower()
        absolute = Path(query).is_absolute()

        def rank(path: str) -> int | None:
            p, base = path.lower(), path.rsplit("/", 1)[-1].lower()
            if p.startswith(q):
                return 0
            if base.startswith(q):
                return 1
            if q in base:
                return 2
            if q in p:
                return 3
            it = iter(p)
            return 4 if all(ch in it for ch in q) else None     # the letters in order: a loose fuzzy match

        files = self.list()
        scored = []
        for path in files + self.dirs:
            name = path if absolute else self.search_names[path]
            r = rank(name.rstrip("/"))
            if r is not None:
                scored.append((r, len(name), path))
        return [p for _, _, p in sorted(scored)[:limit]]


class ProjectHistory(FileHistory):
    """What was sent, from every folder, in one file (FileHistory's format, each entry's comment line naming the
    folder it was sent from): ↑ and Ctrl-R go through this folder's messages first, newest first, then the rest."""

    def __init__(self, filename: str, cwd: Path) -> None:
        self.cwd = str(cwd)
        super().__init__(filename)

    def load_history_strings(self) -> Iterable[str]:
        here: list[str] = []
        elsewhere: list[str] = []
        lines: list[str] = []
        where = ""

        def add() -> None:
            if lines:
                (here if where == self.cwd else elsewhere).append("".join(lines)[:-1])

        if os.path.exists(self.filename):
            with open(self.filename, "rb") as f:
                for raw in f:
                    line = raw.decode("utf-8", errors="replace")
                    if line.startswith("+"):
                        lines.append(line[1:])
                        continue
                    add()
                    lines = []
                    if line.startswith("# "):
                        where = line[2:].split(" · ", 1)[1].strip() if " · " in line else ""
            add()
        return list(reversed(here)) + list(reversed(elsewhere))          # newest first: this folder's are newer

    def store_string(self, string: str) -> None:
        import datetime
        with open(self.filename, "ab") as f:
            f.write(f"\n# {datetime.datetime.now()} · {self.cwd}\n".encode("utf-8", errors="replace"))
            for line in string.split("\n"):
                f.write(f"+{line}\n".encode("utf-8", errors="replace"))


class InputCompleter(Completer):
    def __init__(self, commands: Iterable[str], files: FileIndex) -> None:
        self.commands = sorted(commands)
        self.files = files

    def get_completions(self, document: Any, complete_event: Any) -> Iterable[Completion]:
        text = document.text_before_cursor
        if text.startswith("/") and " " not in text:
            for cmd in self.commands:
                if cmd.startswith(text):
                    yield Completion(cmd, start_position=-len(text))
            return
        word = text.split()[-1] if text and not text[-1].isspace() else ""
        if word.startswith("@"):
            for path in self.files.matches(word[1:]):
                yield Completion("@" + path, start_position=-len(word), display=path)


def find_images(text: str, cwd: Path, max_bytes: int = attachments.OUTPUT_MAX, *,
                remaining: int = attachments.IMAGES_MAX) -> tuple[list[tuple[Path, bytes]], list[str]]:
    """Return the prepared bytes, so sending never reopens the unoptimized file."""
    images: list[tuple[Path, bytes]] = []
    problems: list[str] = []
    seen: set[Path] = set()
    for raw, shell_escaped in _iter_image_candidates(text):
        path = _image_file(raw, cwd, shell_escaped=shell_escaped)
        if path is None or path in seen:
            continue
        seen.add(path)
        if len(images) >= remaining:
            problems.append(f"Only {attachments.IMAGES_MAX} images can be attached per message.")
            break
        try:
            images.append((path, attachments.prepare(attachments.read(path), max_bytes)))
        except (ValueError, OSError) as exc:
            problems.append(f"{path} was not attached ({exc})")
    return images, problems


def clipboard_image() -> bytes | None:
    """The image on the clipboard as PNG bytes, or None. macOS reads it with osascript (PNG, or TIFF converted with
    sips); Linux with wl-paste on Wayland or xclip on X11; Windows with PowerShell."""
    try:
        if sys.platform == "win32":
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "clip.png")
                # The path goes in by the environment: no quoting of a profile folder's name inside the script.
                script = ("Add-Type -AssemblyName System.Windows.Forms, System.Drawing; "
                          "$image = [System.Windows.Forms.Clipboard]::GetImage(); "
                          "if ($image) { $image.Save($env:FREEHAND_CLIP_PNG, "
                          "[System.Drawing.Imaging.ImageFormat]::Png) }")
                subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-STA", "-Command", script],
                               capture_output=True, timeout=15, env={**os.environ, "FREEHAND_CLIP_PNG": path},
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return (Path(path).read_bytes() or None) if os.path.exists(path) else None
        if sys.platform == "darwin":
            with tempfile.TemporaryDirectory() as tmp:
                for cls, name in (("PNGf", "clip.png"), ("TIFF", "clip.tiff")):
                    path = os.path.join(tmp, name)
                    script = (f'set f to (open for access POSIX file "{path}" with write permission)\n'
                              f'try\nwrite (the clipboard as «class {cls}») to f\nend try\nclose access f')
                    subprocess.run(["osascript", "-e", script], capture_output=True, timeout=5)
                    if os.path.getsize(path) if os.path.exists(path) else 0:
                        if cls == "TIFF":
                            png = os.path.join(tmp, "clip.png")
                            subprocess.run(["sips", "-s", "format", "png", path, "--out", png], capture_output=True,
                                           timeout=10)
                            path = png
                        data = Path(path).read_bytes()
                        return data or None
            return None
        if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-paste"):
            types = subprocess.run(["wl-paste", "--list-types"], capture_output=True, text=True, timeout=5).stdout
            if "image/png" in types.split():
                return subprocess.run(["wl-paste", "--type", "image/png"], capture_output=True, timeout=5).stdout or None
        if shutil.which("xclip"):
            targets = subprocess.run(["xclip", "-selection", "clipboard", "-t", "TARGETS", "-o"], capture_output=True,
                                     text=True, timeout=5).stdout
            if "image/png" in targets.split():
                return subprocess.run(["xclip", "-selection", "clipboard", "-t", "image/png", "-o"], capture_output=True,
                                      timeout=5).stdout or None
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def image_path(text: str, cwd: Path) -> Path | None:
    """The image file that *text* names, when the whole text is one path (a file dragged into the terminal)."""
    raw = text.strip()
    quoted = len(raw) > 1 and raw[0] == raw[-1] and raw[0] in "'\""
    if quoted:
        raw = raw[1:-1]
    if "\n" in raw or not re.search(r"\.(png|jpe?g|gif|webp)$", raw, re.I):
        return None
    return _image_file(raw, cwd, shell_escaped=not quoted)


def run_shell(command: str, cwd: Path, max_chars: int = 40000,
              started: Any = None, output: list[bytes] | None = None) -> tuple[int, str]:
    """Run the person's own `!command` in their shell environment. Returns (exit code, output, middle-truncated).
    *started* is given the process, so that it can be stopped (the page's Esc); it runs in a group of its own, so
    stopping it stops what it started too. *output* gets the output as it comes, for the screen to show it live."""
    bash = osutil.find_bash()
    if bash is None and osutil.WINDOWS:
        return 127, f"bash: {osutil.NO_BASH}"
    env = osutil.bash_env(dict(os.environ))
    proc = osutil.popen(osutil.bash_argv(bash or "bash", command, env), cwd=cwd, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env)
    if started:
        started(proc)
    chunks = output if output is not None else []
    try:
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read1(65536)
            if not chunk:
                break
            chunks.append(chunk)
        proc.wait()
    except BaseException:                         # Ctrl-C in the terminal: the command goes with it
        stop_shell(proc)
        raise
    return proc.returncode, truncate_middle(b"".join(chunks).decode("utf-8", "replace"), max_chars, None)


def shown_so_far(chunks: list[bytes], limit: int = 200_000) -> str:
    """The end of what a running command has written, as text, for its live tail: a line a progress bar redraws
    with carriage returns as it now stands."""
    text = b"".join(chunks[-200:])[-limit:].decode("utf-8", "replace").replace("\r\n", "\n")
    return "\n".join(line.rstrip("\r").rsplit("\r", 1)[-1] for line in text.split("\n"))


def stop_shell(proc: Any) -> None:
    import signal
    proc.stopped_by_person = True                 # Windows ends it with exit code 1, which says nothing: see stopped()
    osutil.kill_tree(proc, signal.SIGTERM)
    deadline = time.monotonic() + 2
    if not osutil.WINDOWS and proc.stdout is not None:
        import select
        # A child can outlive the shell and keep run_shell blocked in read1. Wait for hangup, not readable data,
        # before reaping the group leader so its process group can still be stopped within the same grace period.
        pipe = select.poll()
        pipe.register(proc.stdout, select.POLLHUP)
        if not pipe.poll(2000):
            osutil.kill_tree(proc)
            proc.wait()
            return
    try:
        proc.wait(max(0, deadline - time.monotonic()))
    except (OSError, subprocess.TimeoutExpired):
        osutil.kill_tree(proc)
    proc.wait()


def stopped(proc: Any) -> bool:
    """Whether the person's command ended because it was stopped: a signal on POSIX, stop_shell() on Windows."""
    return proc.returncode is not None and (proc.returncode < 0 or getattr(proc, "stopped_by_person", False))
