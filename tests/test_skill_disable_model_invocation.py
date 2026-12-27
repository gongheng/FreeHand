"""A skill marked `disable-model-invocation: true` stays available to the person but is not put in the model's
context, the same way Claude Code and Pi treat that frontmatter field."""
from freehand import session, usercommands


def _skill(root, name, front):
    d = root / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\n" + front + "\n---\n# body\n", encoding="utf-8")
    return d


def test_disable_model_invocation_keeps_skill_out_of_context_but_in_slash_menu(tmp_path, isolated_home):
    _skill(isolated_home / "skills", "manual-skill",
           "name: manual-skill\ndescription: only run by hand\ndisable-model-invocation: true")
    _skill(isolated_home / "skills", "normal-skill",
           "name: normal-skill\ndescription: for the model")

    block = session.context_block(tmp_path)

    # The person can still invoke it explicitly ...
    names = [c["name"] for c in usercommands.available(tmp_path)]
    assert "manual-skill" in names
    assert "normal-skill" in names

    # ... but only the normal skill is described to the model.
    assert "normal-skill" in block
    assert "manual-skill" not in block, "disable-model-invocation: true skill leaked into the model context"
    assert "only run by hand" not in block


def test_disable_model_invocation_accepts_yes_and_case(tmp_path, isolated_home):
    _skill(isolated_home / "skills", "s1", "description: one\ndisable-model-invocation: yes")
    _skill(isolated_home / "skills", "s2", "description: two\ndisable-model-invocation: TRUE")
    block = session.context_block(tmp_path)
    assert "s1" not in block and "s2" not in block


def test_incomplete_skill_header_stays_manual_even_when_the_flag_is_beyond_the_limit(tmp_path, isolated_home):
    root = isolated_home / "skills"
    _skill(root, "manual-long", "description: Only by hand\n#" + "x" * 65536 + "\ndisable-model-invocation: true")
    _skill(root, "ordinary", "description: For the model")
    assert "manual-long" in [c["name"] for c in usercommands.available(tmp_path)]
    block = session.context_block(tmp_path)
    assert "manual-long" not in block and "Only by hand" not in block
    assert "ordinary" in block
