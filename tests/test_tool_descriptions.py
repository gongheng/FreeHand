"""Only interactive turns ask for bash descriptions, independently of optional progress updates."""
from __future__ import annotations

import io

import pytest
from rich.console import Console

from fake_providers import FakeAnthropic, FakeChat, text, tool_use
from fakes import FakeResponses, call, say
from test_progress_updates import agent, fake
from freehand import ui
from freehand.control import doing
from freehand.runtime.agent import tool_specs


def test_interactive_protocol_requires_description_and_returns_fresh_specs():
    specs = tool_specs("someone")
    params = specs[0]["parameters"]
    assert set(params["properties"]) == {"command", "timeout_s", "description"}
    assert params["required"] == ["command", "description"]
    description = params["properties"]["description"]
    assert description["type"] == "string"
    for guidance in ("active voice", "person's language", "Do not echo", "5–10", "pipes", "Discard all local changes"):
        assert guidance in description["description"]
    params["properties"].pop("description")
    params["required"].remove("description")
    assert tool_specs("someone")[0]["parameters"]["required"] == ["command", "description"]


@pytest.mark.parametrize("provider", ["openai-responses", "openai-chat", "anthropic"])
@pytest.mark.parametrize("enabled", [False, True])
def test_descriptions_survive_all_providers_and_progress_toggle_without_extra_requests(tmp_path, provider, enabled):
    args = {"command": "printf actual-output", "description": "检查回归测试"}
    script = {"openai-responses": [[call("bash", 1, **args)], [say("Done")]],
              "openai-chat": [{"tool_calls": [("bash", args)]}, {"content": "Done"}],
              "anthropic": [[tool_use("bash", 1, **args)], [text("Done")]]}[provider]
    srv = {"openai-responses": FakeResponses, "openai-chat": FakeChat, "anthropic": FakeAnthropic}[provider](script * 2)
    try:
        a = agent(tmp_path, srv, provider, progress_updates=enabled)
        seen = []
        a.observer = lambda kind, data: seen.append((kind, data))
        assert a.submit("check") == ("replied", "Done")
        assert len(srv.requests) == 2
        a.cfg["progress_updates"] = not enabled
        a.load_prompt()
        assert a.tools == tool_specs(a.user)
        assert a.submit("check again") == ("replied", "Done")
        assert len(srv.requests) == 4
        for request in srv.requests:
            tool = request["tools"][0]
            tool = tool.get("function", tool)
            schema = tool.get("parameters", tool.get("input_schema"))
            assert schema["required"] == ["command", "description"]
            assert schema["properties"]["description"]["type"] == "string"
        assert next(d for k, d in seen if k == "tool_start")["args"] == args
        assert "actual-output" in next(d for k, d in seen if k == "tool_end")["result"]
    finally:
        srv.close()


@pytest.mark.parametrize("provider", ["openai-responses", "openai-chat", "anthropic"])
def test_headless_runs_omit_description_even_with_progress_updates(tmp_path, provider):
    srv = fake(provider, [None, "Done."])
    try:
        a = agent(tmp_path, srv, provider, progress_updates=True)
        assert a.run() == 0
        assert len(srv.requests) == 2
        for request in srv.requests:
            tool = request["tools"][0]
            tool = tool.get("function", tool)
            schema = tool.get("parameters", tool.get("input_schema"))
            assert set(schema["properties"]) == {"command", "timeout_s"}
            assert schema["required"] == ["command"]
            assert "bash -lc" in tool["description"]
    finally:
        srv.close()


def test_resuming_uses_the_current_interface_not_the_original_session(tmp_path):
    srv = FakeResponses([[say("First")], [say("Second")], [say("Third")]])
    try:
        a = agent(tmp_path, srv, progress_updates=False)
        assert a.submit("interactive") == ("replied", "First")
        assert ui.run_headless(a.h, console=Console(file=io.StringIO()), message="script") == (0, "Second")
        assert a.submit("interactive again") == ("replied", "Third")
        params = [r["tools"][0]["parameters"] for r in srv.requests]
        assert ["description" in p["properties"] for p in params] == [True, False, True]
        assert params[1]["required"] == ["command"]
    finally:
        srv.close()


def test_activity_prefers_a_bounded_plain_text_description_and_keeps_command_fallback():
    event = {"type": "tool_start", "name": "bash", "args": {"command": "  pytest -q\nmore"}}
    assert doing(event, None) == {"kind": "command", "text": "pytest -q"}
    for value in (None, {}, 5, "  "):
        event["args"]["description"] = value
        assert doing(event, None)["text"] == "pytest -q"
    event["args"]["description"] = "  检查\n 回归测试 "
    assert doing(event, None)["text"] == "检查 回归测试"
    event["args"]["description"] = "x" * 500
    assert len(doing(event, None)["text"]) == 120
