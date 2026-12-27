"""Slash commands that are messages: the person's own (a Markdown file each), the skills by name, and two that come
with Freehand (/init, /review). Typed as `/name more words`, they send their text to the model, with the words put
in at `$ARGUMENTS` (or after it). They decide nothing for the model: they are what the person would type, kept.

Where they are looked for, a later one replacing an earlier one of the same name:
  ~/.freehand/commands/NAME.md                     the person's own
  <repository>/.freehand/commands/NAME.md          the project's, in a folder the person trusts (as its skills)
A file may open with `---` lines holding `description: ...`, shown in the `/` menu."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from freehand import session
from freehand.runtime import auth

NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
BUILTIN = {
    "init": ("write an AGENTS.md for this repository",
             "Look through this repository and write an AGENTS.md at its root for coding agents that work here: "
             "how to set it up, build, lint and run the tests (the exact commands), how the code is laid out, and "
             "the conventions and rules that matter here. Keep it short and specific to this repository. If there "
             "is an AGENTS.md already, improve it rather than starting over.\n\n$ARGUMENTS"),
    "review": ("review the uncommitted changes",
               "Review my uncommitted changes (`git diff` and `git diff --staged`, and new files) as a careful "
               "reviewer would: bugs, missed cases, and anything that does not do what it seems to mean, most "
               "important first, each with the file and line. Do not change any file.\n\n$ARGUMENTS"),
}


def command_dirs(cwd: Path, project: bool = True) -> list[Path]:
    dirs = [auth.home() / "commands"]
    if project:
        cwd = cwd.resolve()
        for base in dict.fromkeys([session.git_root(cwd) or cwd, cwd]):
            dirs.append(base / ".freehand" / "commands")
    return dirs


def available(cwd: Path, project: bool = True, taken: Any = ()) -> list[dict[str, str]]:
    """Each command: name (without the /), description, kind ("builtin", "file" or "skill") and, for a file or a
    skill, its path. Names in *taken* (Freehand's own commands) are left out: those keep their meaning."""
    found: dict[str, dict[str, str]] = {}
    for name, (about, _) in BUILTIN.items():
        found[name] = {"name": name, "description": about, "kind": "builtin", "path": ""}
    for skill in session.skills(cwd, project):
        name = skill["name"].lower()
        if NAME.fullmatch(name):
            found[name] = {"name": name, "description": skill["description"][:200] or "a skill",
                           "kind": "skill", "path": skill["path"]}
    for root in command_dirs(cwd, project):
        for f in sorted(root.glob("*.md")) if root.is_dir() else []:
            name = f.stem.lower()
            if not NAME.fullmatch(name):
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="replace")[:20000]
            except OSError:
                continue
            about = session.front_matter(text).get("description") or _first_line(text)
            found[name] = {"name": name, "description": " ".join(about.split())[:200], "kind": "file",
                           "path": str(f)}
    gone = {str(t).lstrip("/") for t in taken}
    return sorted((c for c in found.values() if c["name"] not in gone), key=lambda c: c["name"])


def expand(cwd: Path, text: str, project: bool = True, taken: Any = ()) -> str | None:
    """The message a `/name words` stands for, or None when no such command is here."""
    parts = text.split(maxsplit=1)
    if not parts:
        return None
    if not parts[0].startswith("/"):
        return expand_inline(cwd, text, project, taken)
    name, args = parts[0][1:].lower(), parts[1].strip() if len(parts) == 2 else ""
    commands = available(cwd, project, taken)
    command = next((c for c in commands if c["name"] == name), None)
    if command is None:
        return None
    if command["kind"] == "builtin":
        body = BUILTIN[name][1]
    elif command["kind"] == "skill":
        return _with_skills(args, inline_names(text.strip()), commands, leading=name)
    else:
        try:
            body = _without_front_matter(Path(command["path"]).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            return None
    if "$ARGUMENTS" in body:
        body = body.replace("$ARGUMENTS", args)
    elif args:
        body = body.rstrip() + "\n\n" + args
    return body.strip()


INLINE = re.compile(r"(?<!\S)/([a-z0-9][a-z0-9_-]{0,39})(?![\w/.-])", re.I)


def prose(text: str) -> str:
    """Hide code from both completion and expansion, including unfinished examples while typing."""
    if "`" not in text and "~~~" not in text:
        return text
    lines = []
    fence = ticks = ""
    for line in text.split("\n"):
        if fence:
            marker = line.strip()
            if marker.startswith(fence) and not marker.strip(fence[0]):
                fence = ""
            lines.append("")
            continue
        opener = re.match(r"\s*(`{3,}|~{3,})", line)
        if opener:
            fence, ticks = opener[1], ""
            lines.append("")
            continue
        parts = re.split(r"(`+)", line)
        for i, part in enumerate(parts):
            if i % 2:
                ticks = "" if ticks == part else ticks or part
            elif ticks:
                parts[i] = ""
        lines.append("".join(parts))
    return "\n".join(lines)


def inline_names(text: str) -> list[str]:
    return list(dict.fromkeys(m[1].lower() for m in INLINE.finditer(prose(text))))


def _with_skills(text: str, names: list[str], commands: list[dict[str, str]], leading: str = "") -> str:
    skills = {c["name"]: c for c in commands if c["kind"] == "skill"}

    def note(name: str) -> str:
        return f"Use the `{name}` skill: read {skills[name]['path']} first and follow it."

    notes = [note(n) for n in names if n in skills and n != leading]
    if leading:
        text = (note(leading) + "\n\n" + text).rstrip()
    return text.rstrip() + "\n\n" + "\n".join(notes) if notes else text


def expand_inline(cwd: Path, text: str, project: bool = True, taken: Any = ()) -> str:
    names = inline_names(text) if "/" in text else []
    return _with_skills(text, names, available(cwd, project, taken)) if names else text


def _without_front_matter(text: str) -> str:
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for i, line in enumerate(lines[1:], 1):
            if line.strip() == "---":
                return "\n".join(lines[i + 1:])
    return text


def _first_line(text: str) -> str:
    for line in _without_front_matter(text).splitlines():
        if line.strip():
            return line.strip().lstrip("#").strip()
    return ""
