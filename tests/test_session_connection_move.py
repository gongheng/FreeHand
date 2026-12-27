"""A conversation continues on a model of another saved connection, in the terminal and in the browser."""
from __future__ import annotations

import json

import pytest

from fake_providers import FakeChat
from fakes import FakeResponses, say
from freehand import connections, control, session
from repl_driver import Driver, wait_until


@pytest.fixture
def services(monkeypatch):
    """The default connection is a Responses service; "Work" is a Chat Completions one with its own key."""
    source, work = FakeResponses([[say("from the source")], [say("source again")]]), FakeChat([{"content": "from work"}])
    monkeypatch.setenv("SOURCE_KEY", "fake-source-key")
    session.write_settings({"provider": "openai-responses", "api_base": source.url, "auth": "api_key",
                            "api_key_env": "SOURCE_KEY", "model": "source-model"})
    cid = connections.mutate({"name": "Work", "key": "fake-work-key", "config": {
        "provider": "openai-chat", "api_base": work.url + "/v1", "auth": "api_key"}})["id"]
    connections.mutate({"operation": "models", "id": "current", "models": ["source-model"]})
    connections.mutate({"operation": "models", "id": cid, "models": ["work-model"]})
    try:
        yield source, work, cid
    finally:
        source.close()
        work.close()


def sent_text(request):
    return json.dumps(request.get("messages") or request.get("input"))


def bearer(headers):
    return next(v for k, v in headers.items() if k.lower() == "authorization")


def run(c, text):
    c.send(text)
    wait_until(lambda: not c.busy, what="the turn to end")


def test_terminal_model_picker_moves_a_conversation(tmp_path, services):
    source, work, cid = services
    drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
    try:
        drv.turn("first question")
        d, settings = drv.app.dir, session.settings_path().read_bytes()
        drv.send("/model\r")
        wait_until(lambda: drv.app.asking == "Model", what="model picker")
        drv.send("work-model\r")
        wait_until(lambda: drv.app.asking is None and drv.app.prompt.app.is_running, what="model choice")
        cfg = drv.app.agent.cfg
        assert drv.app.dir == d and (cfg["connection_id"], cfg["model"], cfg["provider"]) == (
            cid, "work-model", "openai-chat")
        assert "Model: work-model · Work" in drv.out and "transcript was converted" in drv.out
        assert json.loads((d / "config.json").read_text())["api_base"] == work.url + "/v1"
        assert session.settings_path().read_bytes() == settings      # new sessions keep their default
        drv.turn("second question")
        assert "from work" in drv.out and work.paths == ["/v1/chat/completions"]
        assert work.requests[0]["model"] == "work-model" and len(source.requests) == 1
        assert bearer(work.headers[0]) == "Bearer fake-work-key"
        assert all(part in sent_text(work.requests[0]) for part in ("first question", "from the source"))
        journal = (drv.app.agent.log_dir / "journal.jsonl").read_text(encoding="utf-8").splitlines()
        assert [e["after"] for e in map(json.loads, journal) if e["kind"] == "connection_switch"] == [cid]
    finally:
        drv.quit()


def test_browser_moves_a_conversation_and_back(tmp_path, services):
    source, work, cid = services
    c = control.Controller(session.create(tmp_path, interactive=True), tmp_path)
    try:
        run(c, "first question")
        settings = session.settings_path().read_bytes()
        c.configure("model", "work-model", cid)
        state = c.state()
        assert (state["connection"], state["model"], state["provider"]) == (cid, "work-model", "openai-chat")
        run(c, "second question")
        assert work.requests[0]["model"] == "work-model" and "first question" in sent_text(work.requests[0])
        c.configure("model", "source-model", "current")
        run(c, "third question")
        assert len(source.requests) == 2 and source.requests[1]["model"] == "source-model"
        assert all(part in sent_text(source.requests[1]) for part in ("first question", "from work"))
        assert bearer(source.headers[1]) == "Bearer fake-source-key"
        assert session.settings_path().read_bytes() == settings
        reopened = control.Controller(c.dir, tmp_path)
        assert reopened.state()["connection"] == "current" and reopened.agent.provider.name == "openai-responses"
        reopened.closed = True
    finally:
        c.closed = True


def test_a_model_of_another_connection_chosen_mid_turn_waits_for_the_turn_to_end(tmp_path, services):
    _, _, cid = services
    c = control.Controller(session.create(tmp_path, interactive=True), tmp_path)
    try:
        c.busy = True
        c.configure("model", "work-model", cid)
        assert c.state()["pending"] == {"model": "work-model", "connection": cid}
        c.configure("model", "another-source-model")          # the last choice wins, and it names no connection
        assert c.pending == {"model": "another-source-model"}
        c.configure("model", "work-model", cid)
        assert c.agent.cfg["connection_id"] == "current"
        c.busy = False
        assert c.apply_pending() is None and not c.pending
        assert (c.agent.cfg["connection_id"], c.agent.cfg["model"]) == (cid, "work-model")
    finally:
        c.closed = True


def test_a_queued_message_uses_the_connection_selected_during_the_first_turn(tmp_path, services, monkeypatch):
    source, work, cid = services
    c = control.Controller(session.create(tmp_path, interactive=True), tmp_path)
    original = c.agent.call_model

    def call_model():
        if not source.requests:
            c.configure("model", "work-model", cid)
            c.send("queued question", mode="queue")
        return original()

    try:
        monkeypatch.setattr(c.agent, "call_model", call_model)
        run(c, "first question")
        assert len(source.requests) == len(work.requests) == 1
        assert work.requests[0]["model"] == "work-model"
        assert "queued question" in sent_text(work.requests[0])
        assert c.state()["connection"] == cid and not c.pending
    finally:
        c.closed = True


def test_a_connection_that_cannot_be_used_leaves_the_conversation_where_it_is(tmp_path, services):
    locked = connections.mutate({"name": "Locked", "config": {
        "provider": "anthropic", "auth": "api_key", "api_key_env": "MISSING_KEY"}})["id"]
    c = control.Controller(session.create(tmp_path, interactive=True), tmp_path)
    try:
        before = dict(c.agent.cfg)
        with pytest.raises(control.ControlError, match="Sign in to Locked"):
            c.configure("model", "claude-model", locked)
        with pytest.raises(control.ControlError, match="Connection not found"):
            c.configure("model", "work-model", "no-such-connection")
        assert c.agent.cfg == before and json.loads((c.dir / "config.json").read_text())["model"] == "source-model"
    finally:
        c.closed = True


def test_the_same_api_format_keeps_the_transcript_as_it_is(tmp_path, services):
    source, _, _ = services
    other = FakeResponses([[say("from the other")]])
    c = None
    try:
        cid = connections.mutate({"name": "Other", "key": "fake-other-key", "config": {
            "provider": "openai-responses", "api_base": other.url, "auth": "api_key",
            "api_key_env": "OTHER_KEY", "max_output_tokens": 800}})["id"]
        c = control.Controller(session.create(tmp_path, interactive=True), tmp_path)
        run(c, "first question")
        items = json.loads(json.dumps(c.agent.items))
        c.configure("model", "other-model", cid)
        assert c.agent.items == items and c.agent.cfg["max_output_tokens"] == 800
        run(c, "second question")
        assert other.requests[0]["model"] == "other-model" and other.requests[0]["max_output_tokens"] == 800
        assert bearer(other.headers[0]) == "Bearer fake-other-key" and len(source.requests) == 1
        c.configure("model", "source-model", "current")
        assert c.agent.cfg.get("max_output_tokens") is None      # what the other connection set does not stay
    finally:
        if c:
            c.closed = True
        other.close()


def test_an_effort_the_other_connection_does_not_take_is_not_carried_over(tmp_path, services):
    home, work, cid = services
    changes, _ = connections.session_route(cid, "work-model", tmp_path, "persistent")
    assert changes["reasoning_effort"] in session.model_efforts(changes, "work-model")
    assert changes["reasoning_effort"] != "persistent"
    kept, _ = connections.session_route(cid, "work-model", tmp_path, "low")
    assert kept["reasoning_effort"] == "low"


def test_terminal_model_picker_has_a_list_for_each_connection(tmp_path, services, monkeypatch):
    source, work, cid = services
    connections.mutate({"operation": "models", "id": cid, "models": ["work-model", "work-large"]})
    drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
    asked = {}
    select = drv.app.select

    def recorded(title, rows, **more):
        asked.update(more, rows=rows)
        return select(title, rows, **more)

    monkeypatch.setattr(drv.app, "select", recorded)
    try:
        drv.turn("first question")
        drv.send("/model\r")
        wait_until(lambda: drv.app.asking == "Model", what="model picker")
        assert asked["tabs"][1:] == ["Work"] and asked["tab_of"] == [0, 1, 1]
        assert [label for label, _ in asked["rows"]] == ["source-model", "work-model", "work-large"]
        assert "Continues this conversation on Work" in asked["subtitle"][1]
        drv.send("\x1b[C\x1b[B\r")                     # → the Work list, ↓ its second model: no long way down
        wait_until(lambda: drv.app.asking is None and drv.app.prompt.app.is_running, what="model choice")
        cfg = drv.app.agent.cfg
        assert (cfg["connection_id"], cfg["model"]) == (cid, "work-large")
        drv.send("/model\r")
        wait_until(lambda: drv.app.asking == "Model", what="model picker")
        assert asked["tabs"][0] == "Work" and asked["tab_of"] == [0, 0, 1]     # the list in view is its own now
        drv.send("\x1b[Ctyped-name\r")                 # a name typed in another connection's list is used there
        wait_until(lambda: drv.app.asking is None and drv.app.prompt.app.is_running, what="model choice")
        cfg = drv.app.agent.cfg
        assert (cfg.get("connection_id") or "current", cfg["model"], cfg["provider"]) == (
            "current", "typed-name", "openai-responses")
    finally:
        drv.quit()
