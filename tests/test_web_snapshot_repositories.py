"""Real browser protection messages, with no model requests or mocked restore responses."""
import json

import pytest

from browser_ui import click, review_screenshots
from test_server import project as project_fixture
from test_snapshot_repositories import contents
from test_snapshot_repository_api import nested_turn
from test_web_workbench import start
import test_web_e2e as e2e

project = project_fixture
chrome_page = e2e.chrome_page


def worktree_bytes(controller, folder="."):
    # A concurrent diff can briefly create an index.lock in the nested repository. Compare every byte at rest.
    with controller.snaps._locked():
        return contents(controller.cwd / folder)


def open_changes(page):
    page.eval("void showChanges()")
    page.wait_for("Boolean(document.querySelector('.undo-these'))")


def set_language(page, language):
    page.eval(f"freehandLanguage({json.dumps(language)})")


@pytest.mark.parametrize("language", ["en", "zh"])
def test_undo_explains_the_block_and_individual_files_can_still_be_restored(project, chrome_page, language):
    c, page = nested_turn(project), chrome_page
    before, entries = worktree_bytes(c), c.snaps.entries()
    start(page, project, c.dir.name)
    page.wait_for("view.stream?.readyState === EventSource.OPEN && sessionReady === null")
    set_language(page, language)
    open_changes(page)
    click(page, ".undo-these")
    page.wait_for("dialog.open && Boolean(dialog.querySelector('.row button:last-child'))")
    click(page, "#dialog .row button:last-child")
    words = "checkpoints were kept" if language == "en" else "检查点已保留"
    page.wait_for(f"!dialog.open && document.querySelector('#notice').textContent.includes({json.dumps(words)})")
    assert "tools/helper" in page.eval("document.querySelector('#notice').textContent")
    assert worktree_bytes(c) == before and c.snaps.entries() == entries
    review_screenshots(page, f"nested-repo-undo-blocked-{language}")
    # The suggested escape hatch uses the actual per-file control, not a bypass of the backend check.
    click(page, "#notice .close")
    click(page, '.d-file[data-path="homepage.html"] .d-tools .danger')
    page.wait_for("dialog.open && Boolean(dialog.querySelector('.row button:last-child'))")
    click(page, "#dialog .row button:last-child")
    page.wait_for("!dialog.open && diffData.data.files.length === 1 && "
                  "diffData.data.files[0].path === 'tools/helper'")
    assert (c.cwd / "homepage.html").read_text() == "<h1>Original homepage</h1>\n"
    expected = {p.removeprefix("tools/"): v for p, v in before.items() if p.startswith("tools/")}
    assert worktree_bytes(c, "tools") == expected
    assert c.snaps.entries() == entries and c.agent.meta["model_calls"] == 0
    assert not page.exceptions
    review_screenshots(page, f"nested-repo-ordinary-file-restored-{language}")


@pytest.mark.parametrize("language", ["en", "zh"])
def test_rewind_preview_explains_why_only_the_conversation_can_go_back(project, chrome_page, language):
    c, page = nested_turn(project), chrome_page
    before, entries = worktree_bytes(c), c.snaps.entries()
    start(page, project, c.dir.name)
    page.wait_for("view.stream?.readyState === EventSource.OPEN && sessionReady === null && "
                  "Boolean(document.querySelector('.you .back'))")
    set_language(page, language)
    page.eval("document.querySelector('.you .back').focus()")
    click(page, ".you .back")
    words = "checkpoints were kept" if language == "en" else "检查点已保留"
    page.wait_for(f"dialog.querySelector('.rewind-status')?.textContent.includes({json.dumps(words)})")
    assert page.eval("dialog.querySelector('[name=revert-files]').disabled && "
                     "!dialog.querySelector('[name=revert-files]').checked && "
                     "!dialog.querySelector('.rewind-confirm').disabled")
    assert "tools/helper" in page.eval("dialog.textContent")
    assert worktree_bytes(c) == before and c.snaps.entries() == entries
    review_screenshots(page, f"nested-repo-rewind-blocked-{language}")
    click(page, ".rewind-confirm")
    page.wait_for("!dialog.open && input.value.includes('Update the homepage')")
    assert worktree_bytes(c) == before and c.snaps.entries() == entries
    assert not c.messages() and not page.exceptions and c.agent.meta["model_calls"] == 0
