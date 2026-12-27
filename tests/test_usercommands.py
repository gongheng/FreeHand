"""Slash commands that are messages: the person's own, the project's (when trusted), skills, /init and /review."""
from __future__ import annotations

import os
import io
from rich.console import Console

from freehand import hooks, session, ui, usercommands
from freehand.runtime import agent as rt, auth


def test_commands_come_from_files_skills_and_freehand_and_expand_with_their_arguments(tmp_path, isolated_home):
    mine = auth.home() / "commands"
    mine.mkdir(parents=True)
    (mine / "fix-issue.md").write_text("---\ndescription: fix a GitHub issue\n---\nFix issue $ARGUMENTS, with a test.")
    (mine / "Bad Name.md").write_text("ignored")
    project = tmp_path / "proj"
    (project / ".freehand" / "commands").mkdir(parents=True)
    (project / ".freehand" / "commands" / "fix-issue.md").write_text("# The project's own\nFix it the project's way.")
    (project / ".agents" / "skills" / "deploy").mkdir(parents=True)
    (project / ".agents" / "skills" / "deploy" / "SKILL.md").write_text(
        "---\nname: deploy\ndescription: ship it\n---\nsteps")

    names = {c["name"]: c for c in usercommands.available(project, project=True, taken=["/review"])}
    assert set(names) == {"init", "fix-issue", "deploy"}                     # /review is taken; a bad name is not
    assert names["fix-issue"]["description"] == "The project's own"          # the project's replaces the person's
    expected = "# The project's own\nFix it the project's way.\n\n42"
    assert usercommands.expand(project, "/fix-issue 42", project=True) == expected
    assert usercommands.expand(project, "/fix-issue 42", project=False) == "Fix issue 42, with a test."
    skill = os.path.join("deploy", "SKILL.md")
    assert f"{skill} first" in usercommands.expand(project, "/deploy staging", project=True)
    assert usercommands.expand(project, "/deploy", project=False) is None   # an untrusted folder's skills stay out
    assert usercommands.expand(project, "/init", project=False).startswith("Look through this repository")
    assert "Do not change any file." in usercommands.expand(project, "/review", project=False)
    assert usercommands.expand(project, "/nothing here", project=False) is None


def test_run_headless_uses_session_workdir_for_hooks_renderer_and_commands(tmp_path, isolated_home, monkeypatch):
    project = tmp_path / "proj"
    (project / ".freehand" / "commands").mkdir(parents=True)
    (project / ".freehand" / "commands" / "greet.md").write_text("Say hello to $ARGUMENTS", encoding="utf-8")
    session.set_trust(project, True)
    session_dir = session.create(project, interactive=False)
    seen: dict[str, object] = {}
    monkeypatch.setattr(hooks, "attach", lambda ag, sdir, wd: seen.setdefault("hook_cwd", wd))
    monkeypatch.setattr(session, "credentials_problem", lambda cfg: None)
    monkeypatch.setattr(
        rt.Agent,
        "submit",
        lambda self, text, images=None, **_: (seen.setdefault("submitted", text), ("replied", "ok"))[1],
    )
    rc, summary = ui.run_headless(session_dir, console=Console(file=io.StringIO()), message="/greet world")
    assert rc == 0 and summary == "ok"
    assert seen["hook_cwd"] == project
    assert seen["submitted"] == "Say hello to world"


def test_a_skill_named_in_the_middle_of_a_message_is_expanded(tmp_path, monkeypatch):
    home = tmp_path / "home"
    skill = home / "skills" / "deploy"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: deploy\ndescription: ship it\n---\nSteps\n")
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    out = usercommands.expand(tmp_path, "please /deploy staging", project=False)
    assert out.startswith("please /deploy staging") and "Use the `deploy` skill" in out
    assert usercommands.expand(tmp_path, "see /nothing and a/deploy and /usr/bin", project=False) is None \
        or "skill" not in usercommands.expand(tmp_path, "see /nothing a/deploy", project=False)
    assert "skill" not in usercommands.expand(tmp_path, "x\n```\n/deploy\n```", project=False) \
        if usercommands.expand(tmp_path, "x\n```\n/deploy\n```", project=False) else True
    assert usercommands.inline_names("a /deploy /Deploy\n`b` /x-y") == ["deploy", "x-y"]


def test_skill_combinations_and_code_examples(tmp_path, isolated_home):
    for name in ("audit", "deploy"):
        skill = isolated_home / "skills" / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(f"---\nname: {name}\ndescription: demo\n---\nSteps\n")
    for text in ("/audit then /deploy and /audit", "/audit\n/deploy", "check /audit\n/deploy"):
        out = usercommands.expand(tmp_path, text)
        assert out.count("Use the `audit` skill") == out.count("Use the `deploy` skill") == 1
    for text in ("show `run /deploy now`", "``code ` /deploy ` ``", "example\n~~~~\n```\n /deploy\n~~~~"):
        assert usercommands.inline_names(text) == []


def test_no_command_lookup_for_ordinary_messages(tmp_path, monkeypatch):
    def unexpected(*args):
        raise AssertionError("ordinary messages should not read skill directories")

    monkeypatch.setattr(usercommands, "available", unexpected)
    for text in ("hello", "see /usr/bin", "`run /deploy now`"):
        assert usercommands.expand_inline(tmp_path, text) == text
