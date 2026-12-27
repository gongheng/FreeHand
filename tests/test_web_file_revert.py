"""Full-file revert and recovery from the real Changes panel, without model requests."""
import pytest

from browser_ui import click, review_screenshots
from test_rewind_preview import conversation, finish, message
from test_server import project as project_fixture
from test_web_snapshot_repositories import open_changes, set_language
from test_web_workbench import start
import test_web_e2e as e2e

project = project_fixture
chrome_page = e2e.chrome_page


@pytest.mark.parametrize("status, language", [("M", "en"), ("A", "en"), ("D", "en"), ("A", "zh"), ("M", "zh")])
def test_confirm_whole_file_and_put_it_back(project, chrome_page, status, language):
    c, page = conversation(project), chrome_page
    path = c.cwd / {"M": "README.md", "A": "notes.md", "D": "guide.md"}[status]
    if status != "A":
        path.write_text("# Library\n")
    commit = message(c, "Update the project documentation")
    if status == "D":
        path.unlink()
    else:
        path.write_text("# Library guide\n")
    finish(c, commit)
    mine = "# Library guide\n\nMy notes from the design review.\n"
    if status != "D":
        path.write_text(mine)
    c.mine()
    start(page, project, c.dir.name)
    page.wait_for("view.stream?.readyState === EventSource.OPEN && sessionReady === null")
    set_language(page, language)
    open_changes(page)
    button = ".d-file .d-tools .danger"
    click(page, button)
    page.wait_for("dialog.open")
    if language == "zh":
        page.wait_for("dialog.innerText.includes('手动')")
    text = page.eval("dialog.innerText")
    review_screenshots(page, f"file-revert-{path.stem}-{language}")
    assert path.name in text
    if language == "zh":
        assert ("删除文件" if status == "A" else "还原整个文件") in text
    elif status == "D":
        assert "Restore file" in text
    else:
        assert ("Delete file" if status == "A" else "Revert entire file") in text and "manual edits" in text
    click(page, "#dialog .row button:first-child")
    assert not path.exists() if status == "D" else path.read_text() == mine
    click(page, button)
    click(page, "#dialog .btn.danger")
    page.wait_for("!dialog.open && diffData.data.files.length === 0")
    assert not path.exists() if status == "A" else path.read_text() == "# Library\n"
    page.wait_for("Boolean(document.querySelector('.toast button'))")
    if language == "zh":
        page.wait_for("document.querySelector('.toast button').innerText === '找回改动'")
    review_screenshots(page, f"file-put-back-{path.stem}-{language}")
    click(page, ".toast button")
    page.wait_for("diffData.data.files.length === 1")
    assert not path.exists() if status == "D" else path.read_text() == mine
    assert not page.exceptions and c.agent.meta["model_calls"] == 0
