"""A service that takes seconds to answer: the page is on a chosen project at once, and a message never goes unseen."""
from __future__ import annotations

import json

import pytest

import test_web_timeline as timeline
from freehand import session

page = timeline.page

# Holds the service's answers of one kind until `release()` is called in the page, as a busy service does. A model
# counts as connected, so the welcome is the one that names the project (the fixture's home has no sign-in).
CONNECTED = ("const data = await realApi(path, body); "
             "if (path.startsWith('/api/state') && data) data.ready = true; return data;")
HOLD = ("window.realApi = window.realApi || api; window.held = []; window.asked = []; view.overview.ready = true; "
        "window.release = () => { held.splice(0).forEach((go) => go()); }; "
        "api = async (path, body) => { asked.push(path); "
        "if (%s) await new Promise((go) => held.push(go)); " + CONNECTED + " }")
PROJECT = "path.startsWith('/api/state?cwd=')"


@pytest.fixture()
def other(tmp_path):
    folder = tmp_path / "other-project"
    folder.mkdir()
    return str(folder.resolve())


def where(page):
    return page.eval("document.querySelector('#log .welcome .where b')?.textContent")


def test_a_chosen_project_is_named_before_the_service_answers(page, other):
    page.eval(HOLD % PROJECT)
    before = page.eval("view.cwd")
    page.eval(f"void openFolder({json.dumps(other)})")
    page.wait_for("held.length === 1")
    assert where(page) == "other-project"
    assert page.eval("document.querySelector('#log .welcome .where').getAttribute('aria-busy')") == "true"
    assert page.eval("draftKey()") == f"new:{other}"
    assert page.eval("view.cwd") == before               # its sessions and state have not come yet
    page.eval("release()")
    page.wait_for("!view.opening && !view.going")
    assert page.eval("view.cwd") == other and where(page) == "other-project"
    assert page.eval("document.querySelector('#log .welcome .where').hasAttribute('aria-busy')") is False


def test_a_refresh_meanwhile_does_not_lose_the_chosen_project(page, other):
    page.eval(HOLD % PROJECT)
    page.eval(f"void openFolder({json.dumps(other)})")
    page.wait_for("held.length === 1")
    page.eval("window.refreshed = false; "
              "void loadOverview(undefined, undefined, false).then(() => { refreshed = true; })")   # the timer's
    page.eval("release()")
    page.wait_for("!view.opening && held.length === 1")  # the refresh waited, and now asks about the project chosen
    assert page.eval("asked.filter((path) => path.startsWith('/api/state')).length") == 2
    page.eval("release()")
    page.wait_for("refreshed")
    assert page.eval("view.cwd") == other and where(page) == "other-project"


def test_a_refresh_waiting_for_one_project_follows_the_next_choice_too(page, tmp_path, other):
    last = tmp_path / "last-project"
    last.mkdir()
    target = str(last.resolve())
    # Hold just the two project loads. A refresh released by the first must not request the old project and
    # make the second answer stale. Record where the first message would start a conversation without sending it.
    page.eval("window.realApi = api; window.held = []; window.createdIn = []; view.overview.ready = true; "
              "api = async (path, body) => { "
              "if (path === '/api/sessions' && body) { createdIn.push(body.cwd); return {id: null}; } "
              "if (path.startsWith('/api/state?cwd=') && held.length < 2) "
              "await new Promise(go => held.push(go)); " + CONNECTED + " }")
    page.eval(f"window.first = openFolder({json.dumps(other)}); void 0")
    page.eval("window.refresh = loadOverview(); void 0")
    page.eval(f"window.lastChoice = openFolder({json.dumps(target)}); void 0")
    page.eval("input.value = 'For the last project'; grow(); void send()")
    assert page.eval("held.length") == 2
    page.eval("held[0](); first.then(() => true)")
    page.eval("held[1](); Promise.all([lastChoice, refresh]).then(() => true)")
    page.wait_for("!view.sending && !view.opening")
    assert page.eval("createdIn") == [target]
    assert page.eval("view.cwd") == target


def test_a_word_being_composed_is_not_entered_twice_when_the_project_answers(page, other):
    page.eval(HOLD % PROJECT)
    page.eval(f"void openFolder({json.dumps(other)})")
    page.wait_for("held.length === 1")
    page.eval("window.written = 0; window.realCommand = document.execCommand.bind(document); "
              "document.execCommand = (...args) => { written += 1; return realCommand(...args); }; input.focus()")
    page.call("Input.imeSetComposition", {"text": "ni h", "selectionStart": 4, "selectionEnd": 4})
    assert page.eval("input.value") == "ni h"
    page.eval("release()")
    page.wait_for("!view.opening && !view.going")
    assert page.eval("[input.value, written]") == ["ni h", 0]
    page.call("Input.imeSetComposition", {"text": "ni hao", "selectionStart": 6, "selectionEnd": 6})
    page.call("Input.insertText", {"text": "你好"})
    assert page.eval("input.value") == "你好"
    page.wait_for(f"drafts[{json.dumps('new:' + other)}] === '你好'")


def test_a_first_message_shows_it_is_on_its_way_and_says_when_it_was_not_sent(page, tmp_path, other):
    session.set_trust(tmp_path, True)
    page.eval(HOLD % "path === '/api/sessions' && body")
    written = page.eval("draftKey()")
    page.eval("input.value = 'First message'; grow(); void send()")
    page.wait_for("held.length === 1")
    assert page.eval("input.value") == ""
    note = "document.querySelector('#outbox .starting')"
    assert page.eval(f"!$('outbox').hidden && {note}.querySelector('.queue-preview').textContent") == "First message"
    assert "Starting the conversation" in page.eval(f"{note}.textContent")
    page.eval(f"void openFolder({json.dumps(other)})")   # the person goes elsewhere while it waits
    page.eval("release()")
    page.wait_for("!view.sending && !view.opening")
    assert page.eval(note) is None
    assert not [path for path in page.eval("asked") if path.endswith("/message")]
    assert page.eval(f"drafts[{json.dumps(written)}]") == "First message"
    assert page.eval("input.value") == ""                # not put into the other project's input
    toast = "[...document.querySelectorAll('#toasts .toast')].find((t) => /not sent/i.test(t.textContent))"
    assert "kept as a draft" in page.eval(f"{toast}.textContent")
    page.eval(f"{toast}.querySelector('button').click()")
    page.wait_for("!view.opening && !view.going && input.value === 'First message'")
    assert page.eval("draftKey()") == written


def test_a_message_does_not_go_to_the_project_before_when_the_chosen_one_does_not_open(page, tmp_path):
    missing = str(tmp_path.resolve() / "not-there")
    before = page.eval("view.cwd")
    page.eval("window.realApi = api; window.asked = []; view.overview.ready = true; "
              "api = async (path, body) => { asked.push(path); "
              "if (path.startsWith('/api/state?cwd=')) { await new Promise((go) => window.fail = go); "
              "throw Error('That folder could not be opened.'); } " + CONNECTED + " }")
    page.eval(f"void openFolder({json.dumps(missing)})")
    page.wait_for("Boolean(window.fail)")
    page.eval("input.value = 'For the new project'; grow(); void send()")
    page.eval("fail()")
    page.wait_for("!view.sending && !view.opening")
    try:
        assert not [path for path in page.eval("asked") if path == "/api/sessions" or path.endswith("/message")]
        assert page.eval("view.cwd") == before and page.eval("view.going") is None
        assert where(page) == tmp_path.resolve().name
        assert page.eval(f"drafts[{json.dumps('new:' + missing)}]") == "For the new project"
        assert page.eval("input.value") == ""
    finally:
        page.eval("api = realApi")
