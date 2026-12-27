"""@file completion, image paths in messages, and !command."""
from __future__ import annotations

import os
import re
import subprocess

import pytest
from prompt_toolkit.document import Document

from fakes import FakeResponses, say
from freehand import inputs, session
from repl_driver import Driver, wait_until

# A backslash is part of a file's name on POSIX and always a separator on Windows; WSL is Linux.
posix_names = pytest.mark.skipif(os.name == "nt", reason="needs a backslash in a file name, or stands in for WSL")

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def completions(completer, text):
    return [c.text for c in completer.get_completions(Document(text), None)]


def test_file_index_in_a_repository_lists_tracked_and_untracked_but_not_ignored(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("out/\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("")
    (tmp_path / "src" / "domain.py").write_text("")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "main.bin").write_text("")
    idx = inputs.FileIndex(tmp_path)
    assert "src/main.py" in idx.list() and "out/main.bin" not in idx.list()
    assert idx.matches("main")[0] == "src/main.py"            # basename prefix beats the substring in domain.py
    assert idx.matches("srcmn")[0] == "src/main.py"            # letters in order; the shorter path first
    c = inputs.InputCompleter(["/model", "/new"], idx)
    assert completions(c, "/mo") == ["/model"]
    assert completions(c, "look at @mai")[0] == "@src/main.py"
    assert completions(c, "plain words") == []


def test_file_index_outside_git_skips_hidden_and_dependency_dirs(tmp_path):
    (tmp_path / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "node_modules" / "x" / "index.js").write_text("")
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "c.txt").write_text("")
    (tmp_path / "notes.md").write_text("")
    assert inputs.FileIndex(tmp_path).list() == ["notes.md"]


def test_project_file_index_refreshes_when_additional_folders_change(tmp_path):
    workspace, reference = tmp_path / "workspace", tmp_path / "reference folder"
    workspace.mkdir()
    reference.mkdir()
    (workspace / "notes.md").write_text("")
    (reference / "notes.md").write_text("")
    (reference / "examples").mkdir()
    (reference / "examples" / "sample.py").write_text("")
    (reference / ".hidden").mkdir()
    (reference / ".hidden" / "secret.py").write_text("")
    index = inputs.FileIndex(workspace, project=workspace)
    assert index.list() == ["notes.md"]
    assert session.set_additional_directory(workspace, workspace, "../reference folder") == [reference.resolve()]
    assert session.set_additional_directory(workspace, workspace, str(reference)) == [reference.resolve()]
    assert set(index.matches("notes")) == {"notes.md", (reference / "notes.md").as_posix()}
    assert (reference / "examples").as_posix() + "/" in index.matches("examples")
    assert index.matches("secret.py") == []
    assert not any(p == tmp_path.as_posix() + "/" for p in index.dirs)
    assert inputs.FileIndex(reference, project=reference).matches("notes") == ["notes.md"]
    session.set_additional_directory(workspace, workspace, str(reference / "examples"))
    assert index.list().count((reference / "examples" / "sample.py").as_posix()) == 1
    session.set_additional_directory(workspace, workspace, str(reference / "examples"), remove=True)
    reference.rename(reference.with_name("moved"))
    assert index.list() == ["notes.md"]
    assert session.set_additional_directory(workspace, workspace, str(reference), remove=True) == []
    assert index.list() == ["notes.md"]


def test_removing_a_replaced_directory_keeps_the_links_registered_target(tmp_path):
    workspace, first, second = (tmp_path / name for name in ("workspace", "first", "second"))
    for path in (workspace, first, second):
        path.mkdir()
    for path in (first, second):
        session.set_additional_directory(workspace, workspace, str(path))
    first.rmdir()
    try:
        first.symlink_to(second, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"cannot create directory symlinks: {exc}")
    # Removing a stale entry must not also remove the folder it now points to.
    assert session.set_additional_directory(workspace, workspace, "../first", remove=True) == [second.resolve()]
    assert session.additional_directories(workspace) == [second.resolve()]


def test_terminal_add_dir_and_remove_dir_update_file_completion(tmp_path):
    workspace, reference = tmp_path / "workspace", tmp_path / "reference"
    workspace.mkdir()
    reference.mkdir()
    (reference / "extra.txt").write_text("")
    srv = FakeResponses([])
    try:
        session.save_setting("api_base", srv.url)
        drv = Driver(session.create(workspace, interactive=True), workspace)
        try:
            assert drv.app.prompt._suggest("@extra") == []
            drv.send("/add-dir ../reference\r")
            wait_until(lambda: session.additional_directories(workspace) == [reference.resolve()], what="added folder")
            drv.wait_idle()
            assert drv.app.prompt._suggest("@extra")[0][1] == (reference / "extra.txt").as_posix()
            assert drv.app.cwd == workspace
            drv.send("/remove-dir ../reference\r")
            wait_until(lambda: not session.additional_directories(workspace), what="removed folder")
            drv.wait_idle()
            assert drv.app.prompt._suggest("@extra") == []
        finally:
            drv.quit()
        assert not srv.requests
    finally:
        srv.close()


def test_images_named_in_a_message_are_found_however_they_are_written(tmp_path):
    (tmp_path / "Screen Shot.png").write_bytes(PNG)
    (tmp_path / "pics").mkdir()
    (tmp_path / "pics" / "a.jpg").write_bytes(b"\xff\xd8\xff" + b"\x00" * 16)
    (tmp_path / "fake.png").write_text("<html>not an image</html>")
    text = (f"compare {tmp_path}/Screen\\ Shot.png with 'pics/a.jpg', and \"{tmp_path}/Screen Shot.png\" again; "
            "also fake.png and missing.png.")
    images, problems = inputs.find_images(text, tmp_path)
    assert [p.name for p, _ in images] == ["Screen Shot.png", "a.jpg"]
    assert images[0][1] == PNG
    assert len(problems) == 1 and "fake.png was not attached (not a valid image)" in problems[0]


def test_a_macos_screenshot_name_with_its_narrow_no_break_space_is_found(tmp_path):
    # macOS writes "…11.27.37\u202fAM.png"; a terminal escapes a dragged file's plain spaces but not that one
    (tmp_path / "Screenshot 2026-11-03 at 11.27.37\u202fAM.png").write_bytes(PNG)
    (tmp_path / "Screenshot 2026-11-03 at 11.27.50\u202fAM.png").write_bytes(PNG)
    text = (f"{tmp_path}/Screenshot\\ 2026-11-03\\ at\\ 11.27.37\u202fAM.png "
            f"{tmp_path}/Screenshot\\ 2026-11-03\\ at\\ 11.27.50\\ AM.png \n对齐一下")    # the second typed by hand
    images, problems = inputs.find_images(text, tmp_path)
    assert [p.name[-9:] for p, _ in images] == ["37\u202fAM.png", "50\u202fAM.png"] and problems == []
    assert inputs.image_path(f"{tmp_path}/Screenshot\\ 2026-11-03\\ at\\ 11.27.37\u202fAM.png", tmp_path) is not None


@pytest.mark.skipif(os.name != "nt", reason="a native Windows path")
@pytest.mark.parametrize("quote", ["", '"'])
def test_a_native_windows_path_names_an_image(tmp_path, quote):
    (tmp_path / "Pictures").mkdir()
    path = tmp_path / "Pictures" / "shot.png"
    path.write_bytes(PNG)
    assert "\\" in str(path)
    spelling = quote + str(path) + quote
    images, problems = inputs.find_images(f"what is in {spelling}?", tmp_path)
    assert [p for p, _ in images] == [path] and problems == []
    assert inputs.image_path(spelling, tmp_path) == path
    assert inputs.image_path(r"Pictures\shot.png", tmp_path) == path     # relative, as Explorer's address bar shows


@pytest.fixture
def wsl_image(tmp_path, monkeypatch):
    # The converter owns the mount layout; it need not be /mnt/c or even the C drive.
    path = tmp_path / "mounted drive" / "shot.png"
    path.parent.mkdir()
    path.write_bytes(PNG)
    calls = []
    run = subprocess.run

    def convert(args, **kwargs):
        if args[0] != "wslpath":
            return run(args, **kwargs)
        assert args[:3] == ["wslpath", "-a", "-u"] and len(args) == 4
        assert kwargs == {"capture_output": True, "text": True, "timeout": 2}
        calls.append(args[3])
        return subprocess.CompletedProcess(args, 0, str(path) + "\n", "")

    monkeypatch.setattr(inputs.sys, "platform", "linux")
    monkeypatch.setattr(inputs.subprocess, "run", convert)
    return path, calls


@pytest.mark.parametrize("raw", [
    r"C:\Users\me\Pictures\shot.png",
    "C:/Users/me/Pictures/shot.png",
    r"d:\Pictures\shot.PNG",
    r"Z:\Pictures\shot.png",
    r"\\wsl$\Ubuntu\home\me\shot.png",
    r"\\wsl.localhost\Ubuntu\home\me\shot.png",
    r"\\server\share\shot.png",
    "//server/share/shot.png",
    r"C:\Pictures\$draft\(old)\shot.png",
])
@pytest.mark.parametrize("quote", ["", "'", '"'])
def test_windows_image_paths_are_converted_without_losing_separators(tmp_path, wsl_image, raw, quote):
    path, calls = wsl_image
    spelling = quote + raw + quote
    images, problems = inputs.find_images(f"what is in {spelling}?", tmp_path)
    assert [p for p, _ in images] == [path] and problems == []
    assert images[0][1] == PNG
    assert inputs.image_path("  " + spelling + " \n", tmp_path) == path
    assert calls == [raw, raw]


@pytest.mark.parametrize("raw", [
    r"C:\Users\me\Pictures\Screen Shot.png",
    "D:/Pictures/屏幕 截图.png",
    r"\\wsl$\Ubuntu\home\me\Screen Shot.png",
])
@pytest.mark.parametrize("quote", ["'", '"'])
def test_windows_image_paths_with_spaces_are_converted(tmp_path, wsl_image, raw, quote):
    path, calls = wsl_image
    spelling = quote + raw + quote
    images, problems = inputs.find_images(f"look at {spelling} now", tmp_path)
    assert [p for p, _ in images] == [path] and problems == []
    assert inputs.image_path(spelling, tmp_path) == path
    assert inputs.image_path(raw, tmp_path) == path
    assert calls == [raw, raw, raw]


def test_windows_and_posix_spellings_attach_the_same_image_only_once(tmp_path, wsl_image):
    path, _ = wsl_image
    images, problems = inputs.find_images(f'C:\\Pictures\\shot.png and "{path}"', tmp_path)
    assert [p for p, _ in images] == [path] and problems == []


@pytest.mark.parametrize("failure", ["absent", "timeout", "exit", "empty", "relative", "missing", "directory"])
def test_unavailable_windows_images_do_not_crash_or_use_a_corrupted_path(tmp_path, monkeypatch, failure):
    raw = r"C:\Pictures\shot.png"
    (tmp_path / "C:Picturesshot.png").write_bytes(PNG)
    calls = []

    def convert(args, **kwargs):
        calls.append(args)
        assert args == ["wslpath", "-a", "-u", raw]
        if failure == "absent":
            raise FileNotFoundError("wslpath")
        if failure == "timeout":
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        output = {"exit": str(tmp_path / "C:Picturesshot.png"), "empty": "", "relative": "C:Picturesshot.png",
                  "missing": str(tmp_path / "missing.png"), "directory": str(tmp_path)}[failure]
        return subprocess.CompletedProcess(args, 1 if failure == "exit" else 0, output + "\n", "")

    monkeypatch.setattr(inputs.sys, "platform", "linux")
    monkeypatch.setattr(inputs.subprocess, "run", convert)
    assert inputs.find_images(f"look at {raw}?", tmp_path) == ([], [])
    assert inputs.image_path(raw, tmp_path) is None
    assert len(calls) == 2


@pytest.mark.parametrize("raw", ["missing.png", "/missing/shot.png", "~/missing.png", "C:shot.png",
                                 r"relative\shot.png"])
def test_non_windows_rooted_paths_do_not_run_wslpath(tmp_path, monkeypatch, raw):
    def unexpected(*args, **kwargs):
        pytest.fail("ordinary paths must not run a converter")

    monkeypatch.setattr(inputs.sys, "platform", "linux")
    monkeypatch.setattr(inputs.subprocess, "run", unexpected)
    assert inputs.find_images(raw, tmp_path) == ([], [])
    assert inputs.image_path(raw, tmp_path) is None


def test_windows_paths_are_not_converted_outside_linux(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("WSL conversion must only run on Linux")

    monkeypatch.setattr(inputs.sys, "platform", "darwin")
    monkeypatch.setattr(inputs.subprocess, "run", unexpected)
    assert inputs.find_images(r"C:\Pictures\shot.png", tmp_path) == ([], [])
    assert inputs.image_path(r"C:\Pictures\shot.png", tmp_path) is None


@posix_names
@pytest.mark.parametrize("raw", [r"literal\name.png", r"Screen\ Shot.png", r"C:\Pictures\shot.png"])
@pytest.mark.parametrize("quote", ["", "'", '"'])
def test_literal_image_paths_take_priority_over_shell_unescaping(tmp_path, monkeypatch, raw, quote):
    path = tmp_path / raw
    path.write_bytes(PNG)
    (tmp_path / re.sub(r"\\(.)", r"\1", raw)).write_bytes(PNG)

    def unexpected(*args, **kwargs):
        pytest.fail("an existing literal filename needs no converter")

    monkeypatch.setattr(inputs.sys, "platform", "linux")
    monkeypatch.setattr(inputs.subprocess, "run", unexpected)
    spelling = quote + raw + quote
    images, problems = inputs.find_images(f"look at {spelling}?", tmp_path)
    assert [p for p, _ in images] == [path] and problems == []
    assert inputs.image_path(spelling, tmp_path) == path


@pytest.mark.parametrize("spelling", ["Screen\\ Shot.png", "'Screen Shot.png'", '"Screen Shot.png"',
                                     "./Screen\\ Shot.png", "~/Screen\\ Shot.png"])
def test_posix_image_paths_still_resolve_in_both_entry_points(tmp_path, monkeypatch, spelling):
    path = tmp_path / "Screen Shot.png"
    path.write_bytes(PNG)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))     # what ~ is on Windows
    images, problems = inputs.find_images(f"look at {spelling}?", tmp_path)
    assert [p for p, _ in images] == [path] and problems == []
    assert inputs.image_path(spelling, tmp_path) == path


@pytest.mark.parametrize("data, limit, reason", [(b"not an image", 100, "not a valid image"), (PNG, 1, "too large")])
def test_converted_windows_images_still_get_attachment_validation(tmp_path, wsl_image, data, limit, reason):
    path, _ = wsl_image
    path.write_bytes(data)
    images, problems = inputs.find_images(r"C:\Pictures\shot.png", tmp_path, max_bytes=limit)
    assert images == [] and problems == [f"{path} was not attached ({reason})"]


@posix_names
@pytest.mark.parametrize("pasted", [False, True])
def test_a_windows_image_path_reaches_the_model_as_an_image(tmp_path, wsl_image, pasted):
    srv = FakeResponses([[say("A screenshot.")]])
    raw = r"C:\Users\me\Pictures\shot.png"
    text = f"what is in {raw}?"
    try:
        session.save_setting("api_base", srv.url)
        drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
        drv.turn(f"what is in \x1b[200~{raw}\x1b[201~?" if pasted else text)
        drv.quit()
    finally:
        srv.close()
    parts = srv.requests[0]["input"][-1]["content"]
    assert parts[1]["type"] == "input_image"
    if pasted:
        assert "[Image #1]" in parts[0]["text"] and drv.app.image_paths[1] == str(wsl_image[0])
    else:
        assert parts[0]["text"].endswith(text)
    assert "shot.png·40bytes" in re.sub(r"\s", "", drv.out)


def test_bang_shares_output_and_double_bang_does_not(tmp_path):
    srv = FakeResponses([[say("Seen.")]])
    try:
        session.save_setting("api_base", srv.url)
        drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
        drv.send("!echo visible-output\r")
        wait_until(lambda: "The model will see this output" in drv.out, what="the shared command")
        drv.send("!!echo private-output\r")
        wait_until(lambda: "private-output" in drv.out, what="the private command")
        drv.turn("what did my command print?")
        drv.quit()
    finally:
        srv.close()
    texts = [c.get("text", "") for i in srv.requests[0]["input"] if i.get("role") == "user" for c in i["content"]]
    assert any("$ echo visible-output\nvisible-output\n[exit 0]" in t for t in texts)
    assert not any("private-output" in t for t in texts)


def test_an_image_path_in_a_message_is_attached(tmp_path):
    (tmp_path / "shot.png").write_bytes(PNG)
    srv = FakeResponses([[say("A screenshot.")]])
    try:
        session.save_setting("api_base", srv.url)
        drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
        drv.turn("what is in shot.png?")
        drv.quit()
    finally:
        srv.close()
    parts = srv.requests[0]["input"][-1]["content"]
    assert parts[0]["text"].endswith("what is in shot.png?") and parts[1]["type"] == "input_image"
    assert "shot.png·40bytes" in re.sub(r"\s", "", drv.out)              # long paths wrap; under 1 KB in bytes


def test_menu_in_the_middle_of_a_message_offers_skills_only(tmp_path):
    from freehand import tui
    area = tui.InputArea.__new__(tui.InputArea)
    area.commands = {"/model": "m", "/deploy": "ship"}
    area.skills = ["/deploy", "/debug"]
    area.files = None
    assert [m[0] for m in area._suggest("run /de")] == ["/deploy", "/debug"]
    assert [m[0] for m in area._suggest("use /deploy then /de")] == ["/debug"]
    assert area._suggest("run /mo") == []
    assert [m[0] for m in area._suggest("/mo")] == ["/model"]
    assert [m[0] for m in area._suggest("/deploy then /de")] == ["/debug"]
    assert area._suggest("example `run /de") == []
    assert area._suggest("example\n```sh\nrun /de") == []
    assert [m[0] for m in area._suggest("`run /deploy` then /de")] == ["/deploy", "/debug"]


def test_enter_completes_an_inline_skill_without_sending_the_message(tmp_path, isolated_home):
    skill = isolated_home / "skills" / "deploy"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: deploy\ndescription: ship it\n---\nSteps\n")
    srv = FakeResponses([[say("Done.")]])
    try:
        session.save_setting("api_base", srv.url)
        drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
        drv.send("Please /dep")
        area = drv.app.prompt
        wait_until(area.menu_visible)
        drv.send("\r")
        wait_until(lambda: drv.app.turns_started or area.buffer.text == "Please /deploy ")
        assert not drv.app.turns_started and not srv.requests
        drv.turn("staging")
        text = srv.requests[0]["input"][-1]["content"][0]["text"]
        assert "Please /deploy staging" in text and text.count("Use the `deploy` skill") == 1
        drv.quit()
    finally:
        srv.close()


def test_find_images_scales_linearly_on_large_unbroken_pastes(tmp_path):
    import time
    shot = tmp_path / "shot.png"
    shot.write_bytes(PNG)
    cases = [
        ("x" * 25000, []),
        ("x" * 25000 + " shot.png", [shot]),
        ("x" * 25000 + ".png" * 200 + " shot.png", [shot]),
        ("a" * 25000 + ".png'" * 200 + " 'shot.png'", [shot]),
        (r"\'" * 25000 + " shot.png", [shot]),
        ("\\\\\\.pngx" * 3000 + " shot.png", [shot]),
        ("\\" * 25000 + "\nshot.png", [shot]),
        ("\\ " * 10000 + " shot.png", [shot]),
    ]
    start = time.monotonic()
    for text, expected in cases:
        images, problems = inputs.find_images(text, tmp_path)
        assert [p for p, _ in images] == expected and problems == []
    # Isolate scanner runtime for comma-delimited backslash parity runs (\\\.png yields UNC-like \\.png).
    assert list(inputs._iter_image_candidates(r"\\\.png," * 2500)) == [(r"\\.png", True)] * 2500
    assert time.monotonic() - start < 2.0


def test_find_images_handles_multi_extension_and_apostrophe_edge_cases(tmp_path):
    multi_quoted = tmp_path / "Screen Shot.png.jpg"
    quoted_with_space_ext = tmp_path / "a.png (copy).png"
    multi_unquoted = tmp_path / "chart.png.jpg"
    simple = tmp_path / "a.png"
    newline_in_quotes = tmp_path / "bar.png"
    one = tmp_path / "one.png"
    two = tmp_path / "two.jpg"
    foo = tmp_path / "foo.png"
    for p in (multi_quoted, quoted_with_space_ext, multi_unquoted, simple, newline_in_quotes, one, two, foo):
        p.write_bytes(PNG)
    text = (
        "it's 'a.png', see 'Screen Shot.png.jpg', \"a.png (copy).png\", "
        "\"draft ~no_such_user_54321.png final.png\", ~no_such_user_54321.png, "
        r'foo\.png, one.png,\"two.jpg", and chart.png.jpg.' + ' "bar.png\n"'
    )
    images, problems = inputs.find_images(text, tmp_path)
    assert [p for p, _ in images] == [
        simple, multi_quoted, quoted_with_space_ext, one, two, multi_unquoted, newline_in_quotes,
    ]
    assert problems == []
    assert inputs.find_images(r"foo\\ bar.png", tmp_path) == ([], [])
