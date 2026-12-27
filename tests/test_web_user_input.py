"""The desktop and Web share the question card and its session-scoped SSE updates."""
from fakes import FakeResponses, call, say
from freehand import session
import test_web_e2e as e2e

chrome_page = e2e.chrome_page


def test_question_survives_reload_and_answer_does_not_send_the_draft(tmp_path, isolated_home, chrome_page):
    questions = [{"title": "Format?", "options": ["CSV", "JSON"]}, {"title": "File name?"}]
    srv = FakeResponses([[call("request_user_input", 1, questions=questions)], [say("Ready.")], [say("Saved.")]])
    page = chrome_page
    httpd = e2e._serve_page(tmp_path, srv, page)
    try:
        e2e._type(page, "Add export")
        e2e._press(page, "Enter", 13)
        ready = "view.state && !view.state.busy && !$('questions').hidden"
        page.wait_for(ready)
        hub = httpd.RequestHandlerClass.hub
        sid = page.eval("view.session")
        assert hub.row(session.info(hub.controller(sid).dir))["question_count"] == 2
        page.call("Page.reload")
        page.wait_for("typeof view !== 'undefined' && " + ready)
        e2e._type(page, "Keep this draft")
        page.wait_for("document.querySelector('.question-card').getAnimations().length === 0")
        point = page.eval("""(() => {
            const rect = document.querySelector('.answer-choice').getBoundingClientRect();
            return {x: rect.x + 50, y: rect.y + rect.height / 2};
        })()""")
        for kind in ("mousePressed", "mouseReleased"):
            page.call("Input.dispatchMouseEvent", {"type": kind, "button": "left", "clickCount": 1, **point})
        assert page.eval("document.querySelector('.question-title').innerText") == "Format?"
        assert page.eval("document.querySelector('.question-pager span').innerText") == "1 / 2"
        assert page.eval("document.querySelector('.question-actions .btn').innerText") == "Next"
        assert page.eval("document.querySelector('.question-pager button').disabled")
        assert not page.eval("$('questions').innerText.includes('File name?')")
        page.eval("document.querySelector('.question-actions .btn').click()")
        assert page.eval("document.querySelector('.question-title').innerText") == "File name?"
        assert page.eval("document.querySelector('.question-actions .btn').innerText") == "Send answers"
        assert page.eval("document.querySelector('.question-actions .btn').disabled")
        assert not page.eval("$('questions').innerText.includes('CSV')")
        page.eval("document.querySelectorAll('.custom-answer')[1].focus()")
        page.call("Input.insertText", {"text": "report.csv"})
        page.eval("document.querySelector('.question-pager button').click()")
        assert page.eval("document.querySelector('.answer-choice input').checked")
        page.eval("document.querySelector('.question-pager button:last-child').click()")
        assert page.eval("document.querySelectorAll('.custom-answer')[1].value") == "report.csv"
        assert len(srv.requests) == 2
        page.eval("document.querySelector('.question-actions .btn').click()")
        page.wait_for("$('questions').hidden && document.body.innerText.includes('Saved.')")
        assert page.eval("$('input').value") == "Keep this draft"
        assert "report.csv" in str(srv.requests[2]["input"])
        assert not page.exceptions
    finally:
        httpd.shutdown()
        httpd.server_close()
        srv.close()


def test_sync_question_mirrors_another_tab_and_skips(tmp_path, isolated_home, chrome_page):
    question = call("request_user_input", 1, questions=[{"title": "Which name?"}], wait=True)
    srv = FakeResponses([[question], [say("Skipped it.")]])
    page = chrome_page
    httpd = e2e._serve_page(tmp_path, srv, page)
    try:
        e2e._type(page, "Add export")
        e2e._press(page, "Enter", 13)
        page.wait_for("document.querySelector('.question-label')?.innerText.includes('Waiting')")
        ctl = httpd.RequestHandlerClass.hub.controller(page.eval("view.session"))
        ctl.answer(ctl.state()["questions"][0]["id"], None)
        page.wait_for("$('questions').hidden && document.body.innerText.includes('Skipped it.')")
        assert not page.exceptions
    finally:
        httpd.shutdown()
        httpd.server_close()
        srv.close()


def test_other_answer_survives_collapse_without_interrupting_the_turn(tmp_path, isolated_home, chrome_page):
    question = call("request_user_input", 1, questions=[{"title": "Format?", "options": ["CSV", "JSON"]}], wait=True)
    srv = FakeResponses([[question], [say("Noted.")]])
    page = chrome_page
    httpd = e2e._serve_page(tmp_path, srv, page)
    try:
        e2e._type(page, "Add export")
        e2e._press(page, "Enter", 13)
        page.wait_for("!$('questions').hidden")
        assert page.eval("document.querySelector('.question-actions .btn').disabled")
        page.eval("document.querySelector('.answer-choice').click()")
        page.eval("document.querySelector('.custom-answer').focus()")
        assert page.eval("document.activeElement.classList.contains('custom-answer')")
        page.call("Input.insertText", {"text": "Markdown"})
        assert not page.eval("document.querySelector('.answer-choice input').checked")
        e2e._press(page, "Escape", 27)
        assert page.eval("document.querySelector('.question-body').hidden && view.state.busy && !view.state.stopping")
        page.eval("document.querySelector('.question-toggle').click()")
        assert page.eval("document.querySelector('.custom-answer').value") == "Markdown"
        page.eval("document.querySelector('.custom-answer').focus()")
        e2e._press(page, "Enter", 13)
        page.wait_for("$('questions').hidden && document.body.innerText.includes('Noted.')")
        assert "Markdown" in str(srv.requests[1]["input"])
        assert not page.exceptions
    finally:
        httpd.shutdown()
        httpd.server_close()
        srv.close()


def test_phone_starts_with_one_line_and_keeps_long_options_readable(tmp_path, isolated_home, chrome_page):
    page = chrome_page
    page.call("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 2,
                                                     "mobile": False})
    questions = [{"title": "Report format?", "options": ["CSV", "An option " * 20, "Markdown", "JSON"]}]
    srv = FakeResponses([[call("request_user_input", 1, questions=questions)], [say("Ready.")], [say("Done.")]])
    httpd = e2e._serve_page(tmp_path, srv, page)
    try:
        e2e._type(page, "Add export")
        e2e._press(page, "Enter", 13)
        page.wait_for("!$('questions').hidden && !view.state.busy")
        assert page.eval("document.querySelector('.question-body').hidden")
        page.eval("document.querySelector('.question-toggle').click()")
        assert page.eval("$('questions').scrollWidth === $('questions').clientWidth")
        assert page.eval("document.querySelector('.question-label').innerText") == "Answer to continue from here."
        page.eval("document.querySelector('.question-actions .quiet').click()")
        page.wait_for("$('questions').hidden && document.body.innerText.includes('Done.')")
        assert not page.exceptions
    finally:
        httpd.shutdown()
        httpd.server_close()
        srv.close()
