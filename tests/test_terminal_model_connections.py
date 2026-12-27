"""The terminal picker offers other connections: an unused session starts over there, a conversation moves."""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from fake_providers import FakeChat
from freehand import connections, session, ui
from freehand.runtime import copilot
from freehand.runtime.agent import Agent
from repl_driver import Driver, wait_until


def saved_connections():
    session.write_settings({
        "provider": "openai-responses", "auth": "none", "model": "shared",
        "gateway": {"api_base": "https://gateway.example/v1", "api_key_env": "SOURCE_KEY"},
        "request_extra": {"temperature": 0.4}, "max_output_tokens": 800,
        "context_window": 32000, "reasoning_effort": "high",
    })
    cid = connections.mutate({
        "name": "Work service",
        "config": {"provider": "openai-chat", "api_base": "https://work.example/v1", "auth": "none",
                   "model": "work-default", "reasoning_effort": "low",
                   "model_options": {"work-only": {"context_window": 123456}}},
    })["id"]
    connections.mutate({"operation": "models", "id": "current", "models": ["shared", "source-only"]})
    connections.mutate({"operation": "models", "id": cid, "models": ["work-only", "shared"]})
    return cid


def choose(drv, keys):
    drv.send("/model\r")
    wait_until(lambda: drv.app.asking == "Model", what="model picker")
    drv.send(keys)
    wait_until(lambda: drv.app.asking is None and drv.app.prompt.app.is_running,
               what="model choice")


@pytest.mark.parametrize("keys, model", [("work-only\r", "work-only"),
                                        ("Work service\r", "work-only"),
                                        ("shared\x1b[B\r", "shared")])
def test_pick_other_connection_by_model_or_connection_name(tmp_path, monkeypatch, keys, model):
    cid = saved_connections()
    monkeypatch.setattr(ui, "_fetch_models", lambda cfg: pytest.fail("saved lists must not discover"))
    overrides = {"provider": "openai-responses", "api_base": "https://override.example/v1",
                 "model": "shared", "reasoning_effort": "high", "request_extra": {"temperature": 0.9},
                 "context_window": 32000, "bash_timeout_s": 42}
    before = session.create(tmp_path, interactive=True, overrides=overrides)
    drv = Driver(before, tmp_path)
    drv.app.overrides = overrides.copy()
    try:
        # The source override differs from its saved profile: keep the test's source list offline too.
        monkeypatch.setattr(drv.app, "models", lambda: ["shared", "source-only"])
        choose(drv, keys)
        cfg = drv.app.agent.cfg
        assert cfg["connection_id"] == cid and cfg["model"] == model
        assert cfg["provider"] == "openai-chat" and cfg["api_base"] == "https://work.example/v1"
        assert cfg["gateway"] is None and cfg["request_extra"] is None
        assert cfg["reasoning_effort"] == "low" and cfg["max_output_tokens"] is None
        assert cfg["api_key_env"] != "SOURCE_KEY"
        assert cfg["context_window"] == (123456 if model == "work-only" else session.context_window(model))
        assert cfg["bash_timeout_s"] == 42
        assert drv.app.overrides == {"bash_timeout_s": 42}
        assert drv.app.dir != before and not before.exists() and not drv.app.agent.items
        assert json.loads((drv.app.dir / "config.json").read_text())["connection_id"] == cid
        assert session.read_settings()["active_connection"] == cid
        assert session.read_settings()["connections"]["current"]["config"]["model"] == "shared"
        drv.send("/new\r")
        wait_until(lambda: "New session" in drv.out)
        assert drv.app.agent.cfg["connection_id"] == cid and drv.app.agent.cfg["model"] == model
        assert drv.app.agent.cfg["api_base"] == "https://work.example/v1"
    finally:
        drv.quit()


def test_cancel_and_typing_a_model_keep_the_current_connection(tmp_path, monkeypatch):
    saved_connections()
    monkeypatch.setattr(ui, "_fetch_models", lambda cfg: pytest.fail("saved lists must not discover"))
    before = session.create(tmp_path, interactive=True)
    drv = Driver(before, tmp_path)
    try:
        settings = session.settings_path().read_bytes()
        choose(drv, "\x1b")
        assert drv.app.dir == before and session.settings_path().read_bytes() == settings
        choose(drv, "my-unlisted-model\r")
        assert drv.app.dir == before and drv.app.agent.cfg["connection_id"] == "current"
        assert drv.app.agent.cfg["model"] == "my-unlisted-model"
    finally:
        drv.quit()


def test_existing_conversation_is_never_replaced_by_a_fresh_session(tmp_path, monkeypatch):
    cid = saved_connections()
    before = session.create(tmp_path, interactive=True)
    drv = Driver(before, tmp_path)
    try:
        drv.app.agent.items = [{"role": "user", "content": "keep this conversation"}]
        monkeypatch.setattr(drv.app, "other_connection_models", lambda: [(cid, "Work service", "work-only")])
        rows = []
        monkeypatch.setattr(drv.app, "select", lambda title, offered, **kw: rows.extend(offered))
        drv.app.command("/model")
        assert [m for m, _ in rows] == ["shared", "source-only", "work-only"]    # moving there is offered
        settings = session.settings_path().read_bytes()
        drv.app.switch_connection(cid, "work-only")
        assert drv.app.dir == before and before.exists()
        assert session.settings_path().read_bytes() == settings
    finally:
        drv.quit()


def test_discovery_runs_in_parallel_and_skips_failed_or_unsigned_connections(tmp_path, monkeypatch):
    saved_connections()
    ids = []
    for name in ("First", "Broken", "Last"):
        ids.append(connections.mutate({"name": name, "config": {
            "provider": "openai-chat", "auth": "api_key", "api_base": f"https://{name.lower()}.example/v1",
        }})["id"])
    unsigned = connections.mutate({"name": "Unsigned", "config": {
        "provider": "anthropic", "api_base": "https://api.anthropic.com",
    }})["id"]
    barrier = threading.Barrier(3, timeout=3)
    seen = []

    def discover(cfg):
        assert cfg["connection_id"] != unsigned
        seen.append(cfg.copy())
        barrier.wait()
        if cfg["connection_id"] == ids[1]:
            raise RuntimeError("untrusted service response containing a secret")
        return ["discovered"]

    monkeypatch.setattr(ui, "_fetch_models", discover)
    drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
    # Called from the test's thread, the waiting line would be a second application on the prompt's input, which
    # the Windows console input does not survive; discovery itself is what is tested here.
    monkeypatch.setattr(drv.app, "wait", lambda label, work: (True, work()))
    try:
        settings = session.settings_path().read_bytes()
        rows = drv.app.other_connection_models()
        assert [(name, model) for _, name, model in rows] == [
            ("Work service", "work-only"), ("Work service", "shared"),
            ("First", "discovered"), ("Last", "discovered"),
        ]
        assert {c["connection_id"] for c in seen} == set(ids)
        assert all(c["gateway"] is None and c["api_key_env"] != "SOURCE_KEY" for c in seen)
        assert session.settings_path().read_bytes() == settings
        assert "secret" not in drv.out
    finally:
        drv.quit()


def test_deleted_connection_is_reported_without_replacing_the_session(tmp_path):
    cid = saved_connections()
    before = session.create(tmp_path, interactive=True)
    drv = Driver(before, tmp_path)
    try:
        connections.mutate({"operation": "delete", "id": cid, "confirm": True})
        drv.app.switch_connection(cid, "work-only")
        assert "Connection not found" in drv.out
        assert drv.app.dir == before and before.exists()
        assert session.read_settings()["active_connection"] == "current"
    finally:
        drv.quit()


def test_signed_in_copilot_is_offered_even_when_current_discovery_returns_nothing(tmp_path, monkeypatch):
    saved_connections()
    monkeypatch.setattr(copilot, "ready", lambda: True)
    monkeypatch.setattr(copilot, "available", lambda: True)
    cid = connections.mutate({"name": "GitHub Copilot", "config": {"provider": "copilot"}})["id"]
    connections.mutate({"operation": "models", "id": cid, "models": ["copilot-only"]})
    drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
    try:
        monkeypatch.setattr(drv.app, "models", lambda: [])
        choose(drv, "copilot-only\r")
        cfg = drv.app.agent.cfg
        assert cfg["connection_id"] == cid and cfg["provider"] == "copilot"
        assert cfg["model"] == "copilot-only" and cfg["auth"] == "auto"
        assert cfg["gateway"] is None and cfg["request_extra"] is None and cfg["max_output_tokens"] is None
    finally:
        drv.quit()


def test_first_message_uses_picked_model_endpoint_and_credential(tmp_path):
    saved_connections()
    srv = FakeChat([{"content": "reply from the selected connection"}])
    drv = None
    try:
        cid = connections.mutate({"name": "Local work", "key": "fake-work-key", "config": {
            "provider": "openai-chat", "api_base": srv.url + "/v1", "auth": "api_key",
        }})["id"]
        connections.mutate({"operation": "models", "id": cid, "models": ["local-work-only"]})
        drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
        choose(drv, "local-work-only\r")
        assert drv.app.agent.cfg["connection_id"] == cid
        drv.turn("hello from the terminal")
        assert "reply from the selected connection" in drv.out
        assert len(srv.requests) == 1 and srv.requests[0]["model"] == "local-work-only"
        assert srv.paths == ["/v1/chat/completions"]
        assert srv.headers[0]["authorization"] == "Bearer fake-work-key"
        assert session.read_settings()["connections"][cid]["config"]["model"] == "local-work-only"
    finally:
        if drv:
            drv.quit()
        srv.close()


@pytest.mark.parametrize("length", [201, 1000])
def test_a_saved_model_id_up_to_the_saved_list_limit_can_be_picked(tmp_path, length):
    cid = saved_connections()
    model = "m" * length
    connections.mutate({"operation": "models", "id": cid, "models": [model]})
    drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
    try:
        choose(drv, "Work service\r")
        assert drv.app.agent.cfg["connection_id"] == cid and drv.app.agent.cfg["model"] == model
        assert session.read_settings()["model"] == model
    finally:
        drv.quit()


@pytest.mark.parametrize("model", ["m" * 1001, "", "a\nb", 42, []])
def test_activation_rejects_model_ids_outside_the_saved_list_contract(model):
    cid = saved_connections()
    before = session.settings_path().read_bytes()
    with pytest.raises(ValueError):
        connections.mutate({"operation": "activate", "id": cid, "model": model})
    assert session.settings_path().read_bytes() == before


def test_a_session_used_by_another_client_is_preserved(tmp_path):
    cid = saved_connections()
    before = session.create(tmp_path, interactive=True)
    drv = Driver(before, tmp_path)
    try:
        other = Agent(before)
        other.start()
        other.add_user_context("keep the other client's message")
        assert not drv.app.agent.items
        transcript = (before / "transcript.json").read_bytes()
        settings = session.settings_path().read_bytes()
        drv.app.switch_connection(cid, "work-only")
        assert drv.app.dir == before and before.exists()
        assert (before / "transcript.json").read_bytes() == transcript
        assert session.settings_path().read_bytes() == settings
    finally:
        drv.quit()


def test_a_session_locked_by_another_client_cannot_be_replaced(tmp_path):
    cid = saved_connections()
    before = session.create(tmp_path, interactive=True)
    drv = Driver(before, tmp_path)
    try:
        other = Agent(before)
        other.start()
        settings = session.settings_path().read_bytes()
        with other._session_lock():
            drv.app.switch_connection(cid, "work-only")
        assert drv.app.dir == before and before.exists()
        assert session.settings_path().read_bytes() == settings
    finally:
        drv.quit()


def test_cancelling_slow_discovery_does_not_delay_process_exit():
    code = textwrap.dedent('''
        import sys
        import threading
        from pathlib import Path
        sys.path.insert(0, "tests")
        from freehand import connections, session, tui, ui
        from repl_driver import Driver, wait_until
        from test_terminal_model_connections import saved_connections
        # As conftest does for the tests in this process: stdout is a pipe here, which is no Windows console.
        from prompt_toolkit.output import DummyOutput
        import prompt_toolkit.output.defaults
        prompt_toolkit.output.defaults.create_output = lambda *args, **kwargs: DummyOutput()
        ui.WARM = False
        saved_connections()
        connections.mutate({"name": "Slow", "config": {
            "provider": "openai-chat", "auth": "none", "api_base": "https://slow.example/v1",
        }})
        started = threading.Event()
        def slow(cfg):
            started.set()
            threading.Event().wait(60)
            return ["slow-model"]
        ui._fetch_models = slow
        drv = Driver(session.create(Path.cwd(), interactive=True), Path.cwd())
        drv.send("/model\\r")
        wait_until(started.is_set)
        # Esc is pressed at the waiting line, as a person does, not while the line is still being put up.
        wait_until(lambda: any(app.render_counter for app in tui._questions), what="the waiting line")
        print("waiting", flush=True)
        drv.send("\\x1b")
        wait_until(lambda: drv.app.asking == "Model", what="the picker")
        print("picker", flush=True)
        drv.send("\\x1b")
        wait_until(lambda: drv.app.asking is None and drv.app.prompt.app.is_running, what="the prompt")
        print("prompt", flush=True)
        drv.quit()
        print("cancelled discovery and quit", flush=True)
    ''')
    # Discovery sleeps for a minute: leaving well inside that is what shows it was not waited for.
    try:
        result = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                                capture_output=True, text=True, timeout=30, check=True)
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
        pytest.fail(f"{type(exc).__name__}: reached {exc.stdout!r}; stderr {str(exc.stderr)[-1500:]!r}")
    assert "cancelled discovery and quit" in result.stdout


def test_picker_standard_prices_keep_zero_separate_from_missing(isolated_home):
    isolated_home.mkdir(parents=True, exist_ok=True)
    rates = {"input": 2e-6, "cached_input": 0, "output": 1e-5}
    (isolated_home / "models.json").write_text(json.dumps({"models": {"atlas": {"pricing": rates}}}))
    prices = ui.standard_prices(["atlas", "unknown"])
    assert prices == {"atlas": ["$2", "$0", "—", "$10"]}
    assert "read $0" in ui.price_hint(prices["atlas"])
    assert "write —" in ui.price_hint(prices["atlas"])
