"""A slow working tree must not hold a command, or silently give up file undo."""
import threading

from browser_ui import review_screenshots
from fakes import FakeResponses, call, say
from freehand import snapshots
import test_web_e2e as e2e

chrome_page = e2e.chrome_page


def test_show_skipped_snapshot_for_a_completed_command(tmp_path, isolated_home, chrome_page, monkeypatch):
    release = threading.Event()
    real = snapshots.Snapshots._commit

    def blocked(self, message):
        release.wait(30)
        return real(self, message)

    monkeypatch.setattr(snapshots.Snapshots, "_commit", blocked)
    monkeypatch.setattr(snapshots, "TOOL_WAIT_S", 2.0)
    srv = FakeResponses([[call("bash", 1, command="echo Draft > notes.txt", description="Create notes.txt")],
                         [say("Created notes.txt with the first draft.")]])
    httpd = None
    try:
        httpd = e2e._serve_page(tmp_path, srv, chrome_page)
        e2e._type(chrome_page, "Create notes.txt with a first draft.")
        e2e._press(chrome_page, "Enter", 13)
        chrome_page.wait_for("view.state && !view.state.busy && document.body.innerText.includes('cannot be undone')")
        assert (tmp_path / "notes.txt").is_file()
        chrome_page.wait_for("document.body.innerText.includes('Created notes.txt')")
        review_screenshots(chrome_page, "snapshot-timeout")
    finally:
        release.set()
        if httpd:
            httpd.shutdown()
            httpd.server_close()
        srv.close()


def test_open_project_warms_before_creating_a_session(tmp_path, isolated_home, chrome_page):
    from repl_driver import wait_until
    work = tmp_path / "Demo"
    work.mkdir()
    (work / "notes.txt").write_text("first draft")
    srv = FakeResponses([])
    httpd = e2e._serve_page(work, srv, chrome_page)
    try:
        e2e._type(chrome_page, "Review my notes.")
        wait_until(lambda: (snapshots.store_for(work) / "warm-index").exists(), what="the project's first scan")
        assert not httpd.RequestHandlerClass.hub.controllers and not srv.requests
        review_screenshots(chrome_page, "warm-project")
    finally:
        httpd.shutdown()
        httpd.server_close()
        srv.close()
