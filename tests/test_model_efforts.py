"""Reasoning efforts per model and service, from the catalog's reasoning_options; no inference calls."""
from __future__ import annotations

import pytest

from freehand import cli, modelmetadata, session, ui
from freehand.runtime import auth, providers
from test_provider_conformance import _dummy_agent
import test_workbench as wb

client = wb.client
KIMI = "https://api.moonshot.ai/v1"


def use_kimi(model="kimi-k3.1-pro", effort=None):
    for key, value in {"provider": "openai-chat", "api_base": KIMI, "api_key_env": "MOONSHOT_API_KEY",
                       "model": model, "reasoning_effort": effort}.items():
        if value is not None:
            session.save_setting(key, value)


@pytest.mark.parametrize("options, levels", [
    ([{"type": "effort", "values": ["low", "high", "max"]}], "low high max"),
    ([{"type": "toggle"}], "none high"),                            # off, and on at the default level
    ([{"type": "toggle"}, {"type": "effort", "values": ["max", "minimal", "high"]}], "none high max"),
    ([{"type": "effort", "values": ["max", "none", "low"]}], "none low max"),
    ([], ""),                                                       # thinks, but cannot be set
    ([{"type": "budget_tokens", "min": 1024}], None),               # no Freehand setting for a budget
    (None, None), ("toggle", None), ([{"type": "effort", "values": "low"}], None)])
def test_catalog_reasoning_options_become_freehand_levels(options, levels):
    assert modelmetadata.effort_levels(options) == levels


def test_levels_are_kept_per_service_and_looked_up_by_the_api_host():
    def entry(*options):
        return {"reasoning_options": list(options)}
    effort = lambda *values: {"type": "effort", "values": list(values)}         # noqa: E731
    catalog = {"moonshotai": {"api": KIMI, "models": {"kimi-k3": entry(effort("low", "high", "max"))}},
               "resale": {"api": "https://resale.example/v1", "models": {"kimi-k3": entry({"type": "toggle"})}},
               "anthropic": {"models": {"claude-x": entry(effort("low", "max"))}},
               "google-vertex": {"models": {"claude-x@default": entry()}},
               "twins-a": {"api": "https://twins.example/a", "models": {"m": entry(effort("low", "high"))}},
               "twins-b": {"api": "https://twins.example/b", "models": {"m": entry(effort("high", "max"))}},
               "budget": {"api": "https://budget.example", "models": {"m": entry({"type": "budget_tokens"})}},
               "broken": None}
    table = modelmetadata.build_efforts(catalog)
    assert table == {"api.moonshot.ai": {"kimi-k3": "low high max"}, "resale.example": {"kimi-k3": "none high"},
                     "anthropic": {"claude-x": "low max"}, "google-vertex": {"claude-x@default": ""},
                     "twins.example": {"m": "high"}}                # one host, two providers: what both accept

    def look(base, model):
        return modelmetadata.efforts([table], base, model)
    assert look(KIMI, "kimi-k3") == ["low", "high", "max"]
    assert look("https://resale.example/v1", "moonshotai/kimi-k3") == ["none", "high"]
    assert look("https://api.anthropic.com", "claude-x") == ["low", "max"]          # a provider without an address
    assert look("https://aiplatform.googleapis.com/v1/projects/p/locations/global", "claude-x") == []
    assert look("http://127.0.0.1:4000/v1", "kimi-k3") is None                       # a gateway: not known
    assert look("", "kimi-k3") is None and look(KIMI, "") is None
    assert modelmetadata.clean_efforts({"h": {"m": "low max", "bad": "loud", "n": 3}, "x": []}) == {"h": {"m": "low max"}}


def test_the_bundled_snapshot_has_the_levels_the_services_document():
    def look(base, model):
        return modelmetadata.efforts([modelmetadata.bundled_efforts()], base, model)
    assert look(KIMI, "kimi-k3.1-pro") == ["low", "high", "max"]
    assert look("https://open.bigmodel.cn/api/paas/v4", "glm-5.2") == ["none", "high", "max"]
    assert look("https://api.minimax.io/v1", "MiniMax-M3") == ["none", "high"]
    assert look("https://api.minimax.cn/v1", "MiniMax-M4") == ["low", "medium", "high", "xhigh", "max"]


@pytest.mark.parametrize("effort, offered, fitted", [
    ("medium", ["low", "high", "max"], "high"),                     # a tie goes to the higher level
    ("xhigh", ["low", "high", "max"], "max"),
    ("low", ["none", "high"], "high"),                              # never off in place of a level
    ("none", ["low", "high", "max"], "low"),
    ("max", ["none", "low", "medium", "high", "xhigh"], "xhigh"),
    ("high", ["low", "high"], "high"),
    ("high", [], "high")])                                          # cannot be set: left as it is
def test_an_effort_a_model_does_not_take_becomes_the_nearest_it_does(effort, offered, fitted):
    assert session.fit_effort(effort, offered) == fitted


def test_new_sessions_and_model_switches_get_an_effort_the_model_takes(tmp_path):
    use_kimi(effort="medium")
    cfg = session.new_config(tmp_path, interactive=True)
    assert cfg["reasoning_effort"] == "high" and session.model_efforts(cfg) == ["low", "high", "max"]
    assert session.model_changes({**cfg, "reasoning_effort": "xhigh"}, "kimi-k3.1-pro")["reasoning_effort"] == "max"
    assert "reasoning_effort" not in session.model_changes(cfg, "kimi-k2.7-code")     # set by the model
    assert session.model_efforts(cfg, "kimi-k2.7-code") == []
    assert session.model_efforts({**cfg, "api_base": "http://127.0.0.1:4000/v1"}) == list(ui.EFFORTS)


def test_catalog_sync_stores_the_levels_and_a_model_list_refresh_keeps_them(monkeypatch):
    catalog = {"svc": {"api": "https://svc.example/v1", "models": {"m": {
        "limit": {"context": 1000, "output": 100}, "reasoning_options": [{"type": "toggle"}]}}}}
    monkeypatch.setattr(auth, "get_json", lambda *a, **kw: catalog)
    assert session.sync_catalog() == 1
    assert session.model_efforts({"api_base": "https://svc.example/v1"}, "m") == ["none", "high"]
    monkeypatch.setattr(auth, "get_json", lambda *a, **kw: {"data": [{"id": "m"}]})
    session.refresh_models("token", "https://svc.example/v1", providers.CHAT)
    assert session.model_efforts({"api_base": "https://svc.example/v1"}, "m") == ["none", "high"]


def test_a_model_list_reads_the_synced_levels_once_however_many_models_it_has(tmp_path, monkeypatch):
    catalog = {"svc": {"api": "https://svc.example/v1", "models": {"m": {
        "limit": {"context": 1000, "output": 100}, "reasoning_options": [{"type": "toggle"}]}}}}
    monkeypatch.setattr(auth, "get_json", lambda *a, **kw: catalog)
    assert session.sync_catalog() == 1
    for key, value in {"provider": "openai-chat", "api_base": "https://svc.example/v1", "model": "m"}.items():
        session.save_setting(key, value)
    cfg = session.new_config(tmp_path, interactive=True)
    names = ["m", *(f"other-{i}" for i in range(50))]
    monkeypatch.setattr(ui, "models_now", lambda cfg: names)
    reads, read = [], session.models_cache
    monkeypatch.setattr(session, "models_cache", lambda: reads.append(1) or read())
    efforts = ui.models_reply(cfg)["efforts"]
    # The synced catalog is megabytes: parsed again for every listed model, it held the picker up for seconds.
    assert len(reads) == 1
    assert efforts["m"] == ["none", "high"] and efforts["other-0"] == list(ui.EFFORTS)
    assert efforts == {name: session.model_efforts(cfg, name) for name in names}


def test_a_new_session_looks_its_context_window_up_once(tmp_path, monkeypatch):
    looked, lookup = [], session.context_window
    monkeypatch.setattr(session, "context_window", lambda *a, **kw: looked.append(lookup(*a, **kw)) or looked[-1])
    cfg = session.new_config(tmp_path, interactive=True)
    # Each lookup parses the synced catalog: the second one was for a value that was never used.
    assert looked == [cfg["context_window"]]


def test_the_browser_is_offered_and_may_set_only_the_efforts_of_the_model(client, monkeypatch):
    use_kimi(effort="medium")
    assert client.request("/api/state")[1]["efforts"] == ["low", "high", "max"]
    sid = wb.create(client)
    state = client.request(f"/api/sessions/{sid}")[1]["state"]
    assert state["efforts"] == ["low", "high", "max"] and state["reasoning_effort"] == "high"
    status, error = client.request(f"/api/sessions/{sid}/config", {"key": "reasoning_effort", "value": "medium"})
    assert status == 409 and "low, high or max" in str(error)
    assert client.request(f"/api/sessions/{sid}/config", {"key": "reasoning_effort", "value": "max"})[0] == 200
    changed = client.request(f"/api/sessions/{sid}/config", {"key": "model", "value": "kimi-k2.6"})[1]["state"]
    assert changed["efforts"] == ["none", "high"] and changed["reasoning_effort"] == "high"
    monkeypatch.setattr(ui, "list_models", lambda cfg: ["kimi-k3.1-pro", "kimi-k2.7-code"])
    assert client.request(f"/api/sessions/{sid}/models")[1]["efforts"] == {
        "kimi-k3.1-pro": ["low", "high", "max"], "kimi-k2.7-code": []}


def test_the_command_line_refuses_an_effort_the_model_does_not_take(tmp_path, monkeypatch, capsys):
    use_kimi()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "run_print", lambda *a, **kw: pytest.fail("must not start a session"))
    assert cli.main(["--effort", "medium", "-p", "hi"]) == 2
    assert "kimi-k3.1-pro takes the reasoning effort low, high, max" in capsys.readouterr().err
    assert cli.main(["--model", "kimi-k2.7-code", "--effort", "high", "-p", "hi"]) == 2
    assert "cannot be set" in capsys.readouterr().err


def test_names_said_for_the_levels():
    assert ui.effort_label("none", ["none", "high"]) == "off" and ui.effort_label("high", ["none", "high"]) == "on"
    assert ui.effort_label("high", ["none", "high", "max"]) == "high"
    assert ui.efforts_text(["low", "high", "max"]) == "low, high or max"


@pytest.mark.parametrize("model", ["claude-opus-5-5", "claude-haiku-5-5"])
def test_claude_turns_thinking_off_for_none_instead_of_sending_an_effort_it_rejects(model):
    params = providers.Anthropic().params(_dummy_agent(model, "https://api.anthropic.com", effort="none"))
    assert params["thinking"] == {"type": "disabled"} and "output_config" not in params


@pytest.mark.parametrize("effort", ["none", "high"])
def test_mistral_medium_35_cli_accepts_documented_efforts(tmp_path, monkeypatch, effort):
    monkeypatch.chdir(tmp_path)
    captured = []

    def run_print(task, cwd, overrides, *args, **kwargs):
        cfg = session.new_config(cwd, interactive=False, overrides=overrides)
        captured.append(cfg)
        return 0

    monkeypatch.setattr(cli, "run_print", run_print)
    assert cli.main(["--provider", "openai-chat", "--api-base", "https://api.mistral.ai/v1",
                     "--model", "mistral-medium-3.5", "--effort", effort, "-p", "hi"]) == 0
    assert captured[0]["reasoning_effort"] == effort
    assert session.model_efforts(captured[0]) == ["none", "high"]
    agent = _dummy_agent(captured[0]["model"], captured[0]["api_base"], effort=effort)
    assert providers.Chat().body(agent)["reasoning_effort"] == effort


@pytest.mark.parametrize("effort", ["low", "medium", "xhigh", "max"])
def test_mistral_medium_35_cli_rejects_unsupported_efforts(tmp_path, monkeypatch, capsys, effort):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "run_print", lambda *a, **kw: pytest.fail("must not start a session"))
    assert cli.main(["--provider", "openai-chat", "--api-base", "https://api.mistral.ai/v1",
                     "--model", "mistral-medium-3.5", "--effort", effort, "-p", "hi"]) == 2
    assert "takes the reasoning effort none, high" in capsys.readouterr().err


def test_mistral_medium_35_defaults_fit_without_changing_other_services(tmp_path):
    overrides = {"provider": "openai-chat", "api_base": "https://api.mistral.ai/v1",
                 "model": "mistral-medium-3.5"}
    cfg = session.new_config(tmp_path, interactive=False, overrides=overrides)
    assert cfg["reasoning_effort"] == "high"
    cfg = session.new_config(tmp_path, interactive=False, overrides={**overrides, "reasoning_effort": "none"})
    assert cfg["reasoning_effort"] == "none"
    assert session.model_efforts({**cfg, "api_base": "https://gateway.example/v1"}) == list(ui.EFFORTS)
    assert session.model_efforts({**cfg, "api_base": "https://api.cortecs.ai/v1"}) == []
