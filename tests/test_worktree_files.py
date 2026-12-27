"""Reply files in registered Git worktrees, without granting access to neighbouring directories."""
from __future__ import annotations

import os
import base64
import json
from pathlib import Path
from urllib.parse import quote

import pytest

from freehand import control, server, session, workbench
from browser_ui import click, review_screenshots
from repl_driver import wait_until
from test_gitflow import repo
from test_server import Client
import test_web_e2e as e2e
import test_web_files as files
from test_workbench import git

chrome_page = e2e.chrome_page
launches = files.launches


@pytest.fixture()
def project(tmp_path, monkeypatch):
    # Test files live in pytest's temp tree; do not let the existing temp allowance mask a worktree denial.
    allowed_temp = tmp_path / "allowed-temp"
    allowed_temp.mkdir()
    monkeypatch.setattr(server.tempfile, "gettempdir", lambda: str(allowed_temp))

    def scoped_path(raw):
        return Path(allowed_temp if raw == "/tmp" else raw)

    monkeypatch.setattr(server, "Path", scoped_path)
    monkeypatch.setattr(control, "Path", scoped_path)
    session.save_setting("model", "demo-model")
    client = Client(tmp_path / "project")
    repo(client.hub.cwd)
    session.set_trust(client.hub.cwd, True)
    sid = client.request("/api/sessions", {})[1]["id"]
    try:
        yield client, sid
    finally:
        client.hub.html_previews.close()
        client.close()


def add_worktree(client, target, branch="release-demo"):
    git(client.hub.cwd, "worktree", "add", "-b", branch, str(target))
    notes = target / "docs" / "release notes 中文.md"
    notes.parent.mkdir()
    notes.write_bytes("# Release notes\n\nPrepared in an isolated worktree.\n".encode("utf-8"))  # no \r\n on Windows
    return notes


def endpoint(sid, route, path):
    return f"/api/sessions/{sid}/{route}?path=" + quote(str(path), safe="")


def test_worktree_file_links_preview_download_and_reload(project, tmp_path, launches):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release worktree 中文")
    for raw in (str(notes), notes.as_uri(), "../release worktree 中文/docs/" + notes.name):
        status, data = client.request(endpoint(sid, "file-preview", raw))
        assert status == 200, data
        assert data["text"] == notes.read_text(encoding="utf-8")
        assert data["path"] == str(notes.resolve())
    assert client.request(endpoint(sid, "file-info", notes))[0] == 200
    assert client.raw(endpoint(sid, "download", notes))[1] == notes.read_bytes()
    assert not launches
    assert client.request(f"/api/sessions/{sid}/file-action",
                          {"path": str(notes), "action": "open"})[0] == 200
    assert launches[-1][0] == ["/usr/bin/open", str(notes)]
    client.hub.controllers.pop(sid)
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 200


def test_worktree_images_use_the_same_boundary(project, tmp_path):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    image = notes.with_suffix(".png")
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")
    image.write_bytes(png)
    headers, body = client.raw(endpoint(sid, "file", image))
    assert body == png and headers["Content-Type"] == "image/png"
    assert client.request(endpoint(sid, "file", notes))[0] == 404


def test_unrelated_repositories_parent_paths_and_symlink_escapes_stay_blocked(project, tmp_path, launches):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    other = tmp_path / "unrelated"
    other.mkdir()
    repo(other)
    secret = other / "private.md"
    secret.write_text("Private demo file", encoding="utf-8")
    (tmp_path / "private.md").write_text("Outside the worktree", encoding="utf-8")
    alias = notes.parent / "escape.md"
    alias.symlink_to(secret)
    prefix = tmp_path / "release-other"
    prefix.mkdir()
    (prefix / "private.md").write_text("Not the release worktree", encoding="utf-8")
    for path in (secret, alias, notes.parent / "../../private.md", prefix / "private.md"):
        for route in ("file-preview", "file-info", "download", "file", "pdf"):
            status, data = client.request(endpoint(sid, route, path))
            assert status == 404, data
        assert client.request(f"/api/sessions/{sid}/file-action", {"path": str(path), "action": "open"})[0] == 404
    assert not launches


def test_removed_worktree_is_not_kept_in_an_allowlist(project, tmp_path):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 200
    git(client.hub.cwd, "worktree", "remove", "--force", str(notes.parents[1]))
    notes.parent.mkdir(parents=True)
    notes.write_text("A different folder at the old location", encoding="utf-8")
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 404


def test_stale_registration_does_not_authorize_replaced_directory(project, tmp_path):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    (notes.parents[1] / ".git").unlink()
    repo(notes.parents[1])
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 404


def test_replaced_worktree_symlink_does_not_authorize_another_repository(project, tmp_path):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    target = tmp_path / "unrelated"
    notes.parents[1].rename(target)
    (target / ".git").unlink()
    repo(target)
    (tmp_path / "release").symlink_to(target, target_is_directory=True)
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 404


def test_a_git_pointer_without_registration_is_not_a_worktree(project, tmp_path):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    fake = tmp_path / "fake-worktree"
    fake.mkdir()
    (fake / ".git").write_bytes((notes.parents[1] / ".git").read_bytes())
    secret = fake / "private.md"
    secret.write_text("Not registered in the project", encoding="utf-8")
    assert client.request(endpoint(sid, "file-preview", secret))[0] == 404


def test_pdf_and_html_previews_use_the_worktree_boundary(project, tmp_path):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    pdf = notes.with_suffix(".pdf")
    pdf.write_bytes(b"%PDF-1.4\n%%EOF")
    assert client.request(endpoint(sid, "file-preview", pdf))[1]["kind"] == "pdf"
    assert client.raw(endpoint(sid, "pdf", pdf))[1] == pdf.read_bytes()
    html = notes.with_suffix(".html")
    html.write_text("<h1>Worktree demo</h1>", encoding="utf-8")
    status, data = client.request(endpoint(sid, "file-preview", html))
    assert status == 200 and data["kind"] == "html" and data["preview_url"]


def test_new_worktrees_are_discovered_without_restarting_the_session(project, tmp_path):
    client, sid = project
    target = tmp_path / "new-worktree"
    assert client.request(endpoint(sid, "file-preview", target / "a.txt"))[0] == 404
    notes = add_worktree(client, target)
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 200


def test_current_workdir_not_server_launch_directory_owns_worktrees(project, tmp_path):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    other = tmp_path / "other-project"
    other.mkdir()
    repo(other)
    target = tmp_path / "other-worktree"
    git(other, "worktree", "add", "-b", "other", str(target))
    file = target / "a.txt"
    client.hub.controller(sid).agent.cfg["workdir"] = str(other)
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 404
    assert client.request(endpoint(sid, "file-preview", file))[0] == 200


def test_worktree_session_can_preview_another_worktree(project, tmp_path):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    second = add_worktree(client, tmp_path / "review", "review-demo")
    client.hub.controller(sid).agent.cfg["workdir"] = str(second.parent)
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 200
    # Starting in a subdirectory does not grant the rest of that same working tree.
    assert client.request(endpoint(sid, "file-preview", second.parents[1] / "a.txt"))[0] == 404


def test_git_failure_keeps_local_previews_and_refuses_external_files(project, tmp_path, monkeypatch):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")

    def unavailable(*args, **kwargs):
        raise workbench.WorkbenchError("Git is unavailable")

    monkeypatch.setattr(workbench, "git", unavailable)
    assert client.request(endpoint(sid, "file-preview", "a.txt"))[0] == 200
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 404


@pytest.mark.parametrize("desktop", [False, True])
def test_worktree_markdown_preview_and_context_actions(project, tmp_path, chrome_page, launches, desktop):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    notes.write_text(
        "# Release notes\n\n"
        "Prepared in an isolated Git worktree.\n\n"
        "## Review summary\n\n"
        "| Document | Status |\n| --- | --- |\n"
        "| Markdown report | Ready for review |\n| Supporting data | Ready to download |\n\n"
        "## Next steps\n\n"
        "- Review this document beside the conversation.\n"
        "- Right-click the link to open it in an app or show it in its folder.\n\n"
        "> Demo content only — no personal sessions or project data.\n", encoding="utf-8")
    c = client.hub.controller(sid)
    session.set_title(c.dir, "Review worktree documents")
    c.agent.journal("user", text="Show me the report prepared in the release worktree.")
    c.agent.journal("assistant", text=f"The report is ready for review.\n\n[Release notes](<{notes}>)")
    c.mine()
    page = chrome_page
    if desktop:
        page.call("Page.addScriptToEvaluateOnNewDocument", {"source": """
            window.freehandDesktop = {platform: 'darwin', lastFolder: async () => null,
                rememberFolder: () => {}, onCommand: () => {}, attention: () => {}};
        """})
    page.call("Emulation.setDeviceMetricsOverride", {
        "width": 1440, "height": 960, "deviceScaleFactor": 2, "mobile": False,
    })
    page.navigate(server.address(client.httpd, client.hub))
    page.eval(f"openSession({json.dumps(sid)})")
    page.wait_for("Boolean(log.querySelector('.file-open'))")
    click(page, ".file-open")
    page.wait_for("document.querySelector('.preview-markdown h1')?.textContent === 'Release notes'")
    assert not page.eval("Boolean(document.querySelector('.preview-unavailable'))")
    assert not launches
    variant = "desktop" if desktop else "web"
    review_screenshots(page, f"worktree-preview-{variant}")

    x, y = page.eval("""(() => {
        const box = document.querySelector('.file-open').getBoundingClientRect();
        return [box.x + box.width / 2, box.y + box.height / 2];
    })()""")
    for kind in ("mousePressed", "mouseReleased"):
        page.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "right", "clickCount": 1})
    page.wait_for("Boolean(document.querySelector('.pop'))")
    menu = page.eval("[...document.querySelectorAll('.pop button')].map(b => b.textContent)")
    assert all(label in menu for label in ["Preview in sidebar", "Open with default app", "Show in Finder",
                                           "Download", "Copy path"])
    assert not launches
    review_screenshots(page, f"worktree-context-menu-{variant}")
    click(page, f".pop button:nth-of-type({menu.index('Show in Finder') + 1})")
    wait_until(lambda: len(launches) == 1, what="explicit reveal request")
    assert launches[-1][0] == ["/usr/bin/open", "-R", str(notes)]

    page.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
    click(page, ".file-more")
    page.wait_for("Boolean(document.querySelector('.pop'))")
    click(page, f".pop button:nth-of-type({menu.index('Open with default app') + 1})")
    wait_until(lambda: len(launches) == 2, what="explicit default app request")
    assert launches[-1][0] == ["/usr/bin/open", str(notes)]
    assert not page.exceptions


@pytest.mark.parametrize("mode", ["truncated", "prunable", "bare"])
def test_incomplete_or_inactive_worktree_listings_do_not_grant_access(project, tmp_path, monkeypatch, mode):
    client, sid = project
    quote_mark = "'" if os.name == "nt" else '"'               # Windows has no file names with a double quote
    notes = add_worktree(client, tmp_path / f'release {quote_mark}quoted{quote_mark} 中文')
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 200
    real_git = workbench.git

    def listing(cwd, *args, **kwargs):
        output = real_git(cwd, *args, **kwargs)
        if args == ("worktree", "list", "--porcelain", "-z"):
            if mode == "truncated":
                return output[:-1]
            return output.replace("\0\0", f"\0{mode}\0\0")
        return output

    monkeypatch.setattr(workbench, "git", listing)
    assert client.request(endpoint(sid, "file-preview", notes))[0] == 404


def test_worktree_session_can_preview_the_main_worktree(project, tmp_path):
    client, sid = project
    notes = add_worktree(client, tmp_path / "release")
    client.hub.controller(sid).agent.cfg["workdir"] = str(notes.parents[1])
    assert client.request(endpoint(sid, "file-preview", client.hub.cwd / "a.txt"))[0] == 200
