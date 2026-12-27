"""A provider's own API key (OPENAI_API_KEY, ANTHROPIC_API_KEY) is only sent to that provider's own address.

An address set for another service gets a key only when the config names the variable that holds it.
"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

import pytest

from fake_providers import FakeChat
from fakes import FakeResponses, say
from freehand import cli, connections, session, ui
from freehand.runtime import auth, providers
from freehand.runtime.agent import Agent

OPENAI, ANTHROPIC, OTHER = "sk-openai-made-up", "sk-ant-made-up", "sk-other-made-up"


@pytest.fixture()
def keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", OPENAI)
    monkeypatch.setenv("ANTHROPIC_API_KEY", ANTHROPIC)
    monkeypatch.setenv("OTHER_API_KEY", OTHER)


def turn(tmp_path, **overrides):
    d = session.create(tmp_path, interactive=True, overrides=overrides)
    agent = Agent(d)
    agent.start()
    return d, agent.submit("hi")


@pytest.mark.parametrize("where", ["environment", "saved"])
def test_a_chat_address_set_by_hand_is_not_sent_the_openai_key(tmp_path, monkeypatch, where):
    if where == "environment":
        monkeypatch.setenv("OPENAI_API_KEY", OPENAI)
    else:
        auth.Store().set_api_key("OPENAI_API_KEY", OPENAI)
    srv = FakeChat([{"content": "ok"}])
    try:
        d, result = turn(tmp_path, provider="openai-chat", api_base=srv.url, model="some-model")
    finally:
        srv.close()
    assert result == ("replied", "ok")                       # a local server that needs no key still answers
    assert "authorization" not in srv.headers[0] and OPENAI not in json.dumps(srv.headers)
    assert json.loads((d / "config.json").read_text())["api_key_env"] is None


def test_the_key_named_for_an_address_is_the_one_it_is_sent(tmp_path, keys):
    srv = FakeChat([{"content": "ok"}])
    try:
        turn(tmp_path, provider="openai-chat", api_base=srv.url, model="some-model", api_key_env="OTHER_API_KEY")
    finally:
        srv.close()
    assert srv.headers[0]["authorization"] == f"Bearer {OTHER}"


def test_openai_key_named_on_purpose_for_another_address_is_sent(tmp_path, keys):
    # e.g. a proxy in front of OpenAI: the person said which key, so it is theirs to send
    srv = FakeChat([{"content": "ok"}])
    try:
        turn(tmp_path, provider="openai-chat", api_base=srv.url, model="some-model", api_key_env="OPENAI_API_KEY")
    finally:
        srv.close()
    assert srv.headers[0]["authorization"] == f"Bearer {OPENAI}"


def test_a_responses_address_set_by_hand_is_not_sent_the_openai_key(tmp_path, keys):
    srv = FakeResponses([[say("ok")]])
    try:
        d, result = turn(tmp_path, api_base=srv.url)
    finally:
        srv.close()
    assert result == ("replied", "ok")
    assert not [h for h in srv.headers if "Authorization" in h]
    assert json.loads((d / "config.json").read_text())["api_key_env"] is None


def test_a_session_saved_by_an_older_version_without_a_key_name_does_not_fall_back_to_the_openai_key(tmp_path, keys):
    srv = FakeChat([{"content": "ok"}])
    try:
        d = session.create(tmp_path, interactive=True, overrides={"provider": "openai-chat", "api_base": srv.url,
                                                                 "model": "some-model"})
        cfg = json.loads((d / "config.json").read_text())
        del cfg["api_key_env"]                               # the runtime's default used to stand in for it
        (d / "config.json").write_text(json.dumps(cfg))
        agent = Agent(d)
        agent.start()
        agent.submit("hi")
    finally:
        srv.close()
    assert "authorization" not in srv.headers[0]


@pytest.mark.parametrize("name, key_env", [("openai-responses", "OPENAI_API_KEY"),
                                           ("anthropic", "ANTHROPIC_API_KEY")])
def test_the_providers_own_address_keeps_its_own_key(tmp_path, name, key_env):
    prov = providers.get(name)
    for cfg in ({}, {"api_base": prov.api_base}, {"api_base": prov.api_base + "/"}):
        assert providers.key_env(cfg, prov) == key_env
    assert providers.key_env({"api_base": "https://gateway.example/v1"}, prov) is None
    assert providers.key_env({"api_base": "https://gateway.example/v1", "api_key_env": "GATEWAY_KEY"},
                             prov) == "GATEWAY_KEY"
    assert session.new_config(tmp_path, interactive=True, overrides={"provider": name})["api_key_env"] == key_env
    assert session.new_config(tmp_path, interactive=True, overrides={
        "provider": name, "api_base": "https://gateway.example/v1"})["api_key_env"] is None


def test_chat_completions_has_no_address_of_its_own_so_no_key_of_its_own():
    chat = providers.get(providers.CHAT)
    assert providers.key_env({"api_base": "https://api.openai.com/v1"}, chat) is None
    assert providers.key_env({}, chat) is None


def test_a_rejected_request_that_carried_no_key_says_how_to_name_one(tmp_path, keys):
    srv = FakeChat([("error", 401, {"error": {"message": "missing bearer token"}})])
    try:
        _d, (status, said) = turn(tmp_path, provider="openai-chat", api_base=srv.url, model="some-model")
    finally:
        srv.close()
    assert status == "error" and "none was sent" in said and "--api-key-env" in said
    assert "OPENAI_API_KEY" not in said and "did not accept" not in said


def test_listing_models_at_another_address_does_not_send_the_openai_key(keys, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(auth, "list_models", lambda token, base, **kw: asked.append((token, base)) or [])
    session.save_setting("provider", "openai-chat")
    session.save_setting("api_base", "https://models.example/v1")
    cli.cmd_models(argparse.Namespace(provider=None, sync=False))
    assert asked and asked[0] == (None, "https://models.example/v1")
    session.save_setting("api_key_env", "OTHER_API_KEY")
    cli.cmd_models(argparse.Namespace(provider=None, sync=False))
    assert asked[-1] == (OTHER, "https://models.example/v1")
    capsys.readouterr()


@pytest.mark.parametrize("variable", ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"])
def test_listing_anthropic_models_at_another_address_does_not_send_a_key_from_the_environment(monkeypatch, capsys,
                                                                                               variable):
    # The SDK reads these variables itself when it is given no key.
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            seen.append((self.headers.get("x-api-key"), self.headers.get("Authorization")))
            data = json.dumps({"data": [{"id": "gw-claude", "type": "model", "display_name": "GW Claude",
                                         "created_at": "2026-01-01T00:00:00Z"}],
                               "has_more": False, "first_id": "gw-claude", "last_id": "gw-claude"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv(variable, ANTHROPIC)
        session.save_setting("provider", "anthropic")
        session.save_setting("api_base", f"http://127.0.0.1:{server.server_port}")
        assert cli.cmd_models(argparse.Namespace(provider=None, sync=False)) == 1
        assert seen == [] and "api_key_env" in capsys.readouterr().err
        monkeypatch.setenv("OTHER_API_KEY", OTHER)
        session.save_setting("api_key_env", "OTHER_API_KEY")
        assert cli.cmd_models(argparse.Namespace(provider=None, sync=False)) == 0
        assert seen == [(OTHER, None)] and "gw-claude" in capsys.readouterr().out
    finally:
        server.shutdown()
        server.server_close()


def test_a_saved_connection_to_another_address_does_not_borrow_the_openai_key(tmp_path, keys):
    session.save_setting("connections", {"local": {"name": "Local", "config": {
        "provider": "openai-chat", "api_base": "http://127.0.0.1:9/v1", "model": "some-model"}}})
    cfg = connections.picker_config("local", tmp_path)
    assert cfg["api_key_env"] is None
    status = connections.credential(cfg)
    assert status["variable"] == "" and not status["ready"]


@pytest.mark.parametrize("overrides, shown", [
    ({"api_base": "http://127.0.0.1:4000/v1"}, "No API key via 127.0.0.1:4000: --api-key-env names one"),
    ({"provider": "anthropic", "api_base": "http://127.0.0.1:4000"},
     "Anthropic API · no API key via 127.0.0.1:4000: --api-key-env names one"),
    ({"api_base": "http://127.0.0.1:4000/v1", "api_key_env": "OPENAI_API_KEY"},
     "Using OPENAI_API_KEY in the environment via 127.0.0.1:4000"),
    ({}, "Using OPENAI_API_KEY in the environment"),
])
def test_the_banner_does_not_name_a_key_that_is_not_sent(tmp_path, keys, overrides, shown):
    agent = Agent(session.create(tmp_path, interactive=True, overrides=overrides))
    agent.start()
    assert ui.plan_text(agent) == shown


def test_a_key_typed_for_another_address_is_not_saved_over_the_openai_key(keys):
    auth.Store().set_api_key("OPENAI_API_KEY", OPENAI)
    custom = {"provider": "openai-chat", "api_base": "https://models.example/v1", "model": "some-model"}
    saved = connections.mutate({"operation": "save", "name": "Example", "key": OTHER, "config": custom})
    kept = auth.Store().api_keys()
    assert kept["OPENAI_API_KEY"] == OPENAI                  # a connection of its own keeps a key of its own
    assert kept[f"FREEHAND_CONNECTION_{saved['id'].upper()}_API_KEY"] == OTHER
    # the settings in use have no name of their own to save it under: asked for, not borrowed from OpenAI
    with pytest.raises(connections.WorkbenchError, match="Name the environment variable"):
        connections.mutate({"operation": "save", "id": "current", "name": "Current", "key": OTHER, "config": custom})
    assert auth.Store().api_keys()["OPENAI_API_KEY"] == OPENAI


@pytest.mark.parametrize("source", ["saved", "environment"])
def test_key_whitespace_is_trimmed_for_requests(tmp_path, monkeypatch, source):
    value = "  " + OTHER + "\r\n"
    monkeypatch.delenv("OTHER_API_KEY", raising=False)
    if source == "saved":
        monkeypatch.setattr(auth.Store, "api_keys", lambda self: {"OTHER_API_KEY": value})
    else:
        monkeypatch.setenv("OTHER_API_KEY", value)
    srv = FakeChat([{"content": "ok"}])
    try:
        _, result = turn(tmp_path, provider="openai-chat", api_base=srv.url, model="fake", api_key_env="OTHER_API_KEY")
        assert result == ("replied", "ok")
        assert srv.headers[0]["authorization"] == f"Bearer {OTHER}"
    finally:
        srv.close()


def test_invalid_selected_key_is_not_echoed(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OTHER_API_KEY", OTHER + "\ninvalid")
    srv = FakeChat([])
    try:
        result = cli.main(["--provider", "openai-chat", "--model", "fake", "--api-base", srv.url,
                           "--api-key-env", "OTHER_API_KEY", "-p", "hi"])
        output = capsys.readouterr()
        assert result != 0 and not srv.requests
        assert "OTHER_API_KEY" in output.err
        assert OTHER not in output.out + output.err and "Traceback" not in output.err
    finally:
        srv.close()


def test_invalid_unused_key_does_not_block_plan_login(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", OPENAI + "\ninvalid")
    monkeypatch.setattr(auth.Store, "has_login", lambda self: True)
    assert session.credentials_problem({"provider": providers.RESPONSES, "auth": "auto"}) is None


def test_model_discovery_rejects_an_invalid_selected_key(monkeypatch):
    monkeypatch.setenv("OTHER_API_KEY", OTHER + "\ninvalid")
    monkeypatch.setattr(auth, "list_models", lambda *args: pytest.fail("unexpected model list request"))
    with pytest.raises(auth.NeedLogin, match="OTHER_API_KEY") as error:
        ui._fetch_models({"provider": providers.CHAT, "api_key_env": "OTHER_API_KEY"})
    assert OTHER not in str(error.value)
