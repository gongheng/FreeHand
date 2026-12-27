"""Copilot is exercised offline: the SDK and its authenticated service are never contacted."""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace as NS

import pytest

import freehand
from freehand import cli, connections, copilot_bridge, session, ui
from freehand.runtime import auth, copilot, providers
from freehand.runtime.agent import Agent
from fakes import make_session, meta, transcript


@pytest.fixture(autouse=True)
def no_copilot_credentials(monkeypatch):
    for key in ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "FREEHAND_COPILOT_PYTHON"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(copilot, "available", lambda: True)


def test_login_default_models_logout_without_copying_tokens(monkeypatch, capsys, isolated_home):
    seen = []

    def invoke(operation, *, notify=None, timeout=300, data=None):
        seen.append(operation)
        if operation == "login":
            assert data == {"allow_plaintext": True}
            notify({"login": {"url": "https://github.com/login/device", "code": "TEST-CODE"}})
        status = {"authenticated": operation != "logout", "login": "octocat"}
        copilot.remember(status)
        if operation == "models":
            return {"status": status, "models": [{"slug": "test-model", "name": "Test"}]}
        return status
    monkeypatch.setattr(copilot, "invoke", invoke)
    session.save_setting("model", "old-model")
    assert cli.main(["login", "copilot", "--default", "--no-browser", "--allow-plaintext"]) == 0
    assert "TEST-CODE" in capsys.readouterr().out
    assert session.read_settings()["provider"] == "copilot"
    assert session.read_settings()["connections"]["current"]["config"]["model"] == "old-model"
    assert session.credentials_problem({"provider": "copilot"}) is None
    assert auth.Store().api_keys() == {} and not (isolated_home / "auth.json").exists()
    assert cli.main(["models", "--provider", "copilot"]) == 0
    assert "test-model" in capsys.readouterr().out
    assert cli.main(["status"]) == 0
    assert "GitHub Copilot" in capsys.readouterr().out
    assert cli.main(["logout", "copilot"]) == 0
    assert not copilot.ready()
    assert seen == ["login", "models", "logout"]
    assert json.loads((isolated_home / "copilot-status.json").read_text()) == {
        "authenticated": False, "login": "octocat"}


def test_missing_sdk_or_auth_has_actionable_error(monkeypatch):
    assert "freehand login copilot" in session.credentials_problem({"provider": "copilot"})
    monkeypatch.setattr(copilot, "available", lambda: False)
    assert "Python 3.11+" in session.credentials_problem({"provider": "copilot"})
    with pytest.raises(copilot.CopilotError, match="Install Copilot"):
        copilot.Bridge().request("status")


def test_failed_login_does_not_change_default(monkeypatch, capsys):
    session.save_setting("provider", "anthropic")
    def fail(*args, **kwargs):
        raise copilot.CopilotError("Authorization expired.")
    monkeypatch.setattr(copilot, "invoke", fail)
    assert cli.main(["login", "copilot", "--default", "--no-browser", "--allow-plaintext"]) == 1
    assert session.read_settings()["provider"] == "anthropic"
    assert "Authorization expired" in capsys.readouterr().err


@pytest.mark.parametrize("terminal, answer, started", [
    (True, "y", True), (True, "", False), (True, "no", False), (True, EOFError, False), (False, "y", False)])
def test_cli_login_asks_before_any_device_code_is_issued(terminal, answer, started, monkeypatch, capsys,
                                                         isolated_home):
    # Issue #344: asking after GitHub's approval would throw that approval away on "no".
    calls = []
    def invoke(operation, *, notify=None, timeout=300, data=None):
        calls.append(data)
        return {"authenticated": True, "login": "octocat"}
    def reply(prompt):
        assert "[y/N]" in prompt
        if answer is EOFError:
            raise EOFError
        return answer
    monkeypatch.setattr(copilot, "invoke", invoke)
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: terminal, raising=False)
    monkeypatch.setattr("builtins.input", reply)
    assert cli.main(["login", "copilot", "--no-browser"]) == (0 if started else 1)
    out = capsys.readouterr()
    assert str(isolated_home / "copilot-sdk") in out.out and "keychain turned off" in out.out
    assert calls == ([{"allow_plaintext": True}] if started else [])
    assert ("--allow-plaintext" in out.err) == (not terminal)


def test_connection_and_model_discovery_use_copilot_not_http(monkeypatch, tmp_path):
    copilot.remember({"authenticated": True, "login": "octocat", "token": "must-not-be-saved"})
    assert "token" not in copilot.cached_status()
    p = next(p for p in connections.overview()["presets"] if p["id"] == "copilot")
    result = connections.mutate({"name": p["name"], "config": p["config"], "default": True})
    config = session.new_config(tmp_path, interactive=True)
    assert config["provider"] == "copilot" and config["model"] == "auto"
    assert connections.credential(config)["ready"]
    monkeypatch.setattr(copilot, "invoke", lambda operation: {"status": {"authenticated": True, "login": "octocat"},
                                                           "models": [{"slug": "claude-test", "name": "Claude"}]})
    assert ui.list_models(config) == ["claude-test"]
    assert connections.models({"id": result["id"]}, tmp_path)["models"] == ["claude-test"]


@pytest.mark.parametrize("extra", [{"auth": "none"}, {"auth": "chatgpt"}, {"auth": "api_key"},
                                  {"api_base": "https://example.com"}, {"request_extra": {"model": "bad"}},
                                  {"gateway": {"api_base": "https://example.com"}}])
def test_copilot_connections_reject_other_routes(extra):
    with pytest.raises(ValueError):
        connections.validate({"provider": "copilot", **extra})


def test_history_preserves_text_tools_images_and_edited_order():
    items = [{"role": "user", "content": [{"type": "text", "text": "look"},
             {"type": "image_url", "image_url": {"url": "data:image/png;base64,aW1hZ2U="}}]},
             {"role": "assistant", "content": "working", "tool_calls": [
                 {"id": "call1", "function": {"name": "bash", "arguments": '{"command":"pwd"}'}}]},
             {"role": "tool", "tool_call_id": "call1", "content": "edited result"},
             {"role": "user", "content": "[harness] unchanged"}]
    original = copy.deepcopy(items)
    events = copilot_bridge.history(items)
    assert items == original
    assert [e["type"] for e in events] == ["user.message", "assistant.message", "tool.execution_start",
                                            "tool.execution_complete", "user.message"]
    assert events[0]["data"]["attachments"][0]["data"] == "aW1hZ2U="
    assert events[1]["data"]["toolRequests"][0]["arguments"] == {"command": "pwd"}
    assert events[3]["data"]["result"]["content"] == "edited result"
    assert copilot_bridge.history(items[-1:])[0]["data"]["content"] == "[harness] unchanged"


def test_unsupported_image_url_is_not_silently_discarded():
    with pytest.raises(copilot.CopilotError, match="inline data URLs"):
        copilot_bridge.history([{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}}]}])


def test_stream_accumulates_tool_calls_and_usage_without_executing_them():
    async def run():
        emitted = []
        turn = copilot_bridge.Turn(emitted.append)
        turn.event({"type": "assistant.message", "data": {"content": "old imported answer"}})
        assert not turn.messages
        turn.event({"type": "assistant.turn_start"})
        turn.event({"type": "assistant.usage", "data": {"inputTokens": 12, "outputTokens": 3,
                                                         "cacheReadTokens": 4}})
        turn.event({"type": "assistant.reasoning_delta", "data": {"deltaContent": "thinking"}})
        turn.event({"type": "assistant.message_delta", "data": {"deltaContent": "hello"}})
        turn.event({"type": "assistant.message", "data": {"content": "hello", "chunkIndex": 0, "chunkCount": 2}})
        assert not turn.done.is_set()
        turn.event({"type": "assistant.message", "data": {"content": " world", "chunkIndex": 1, "chunkCount": 2,
                   "toolRequests": [{"toolCallId": "c", "name": "bash", "arguments": {"command": "pwd"}}]}})
        assert turn.done.is_set()
        result = turn.result("test-model")
        assert result["output"]["content"] == "hello world"
        assert json.loads(result["output"]["tool_calls"][0]["function"]["arguments"])["command"] == "pwd"
        assert result["usage"]["input_tokens_details"]["cached_tokens"] == 4
        assert emitted[-1]["event"] == "response.completed"
        assert emitted[-2]["event"] == "response.output_item.done"
    asyncio.run(run())


@pytest.mark.parametrize("error_type", ["service", "max_tool_turns"])
@pytest.mark.parametrize("response_state", ["absent", "missing_usage", "partial_chunk"])
def test_service_errors_are_sanitized(error_type, response_state):
    async def run():
        turn = copilot_bridge.Turn(lambda msg: None)
        if response_state != "absent":
            turn.event({"type": "assistant.turn_start"})
            if response_state == "partial_chunk":
                turn.event({"type": "assistant.usage", "data": {"inputTokens": 2, "outputTokens": 1}})
            turn.event({"type": "assistant.message", "data": {"content": "unfinished",
                       "chunkIndex": 0, "chunkCount": 2 if response_state == "partial_chunk" else 1}})
        turn.event({"type": "session.error", "data": {"message": "Bearer do-not-print", "statusCode": 403,
                   "errorType": error_type}})
        with pytest.raises(copilot.CopilotError) as err:
            turn.result("test")
        assert err.value.status == 403 and "do-not-print" not in str(err.value)
    asyncio.run(run())


class Wire:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

    @classmethod
    def from_dict(cls, data):
        return data


@pytest.mark.parametrize("error_at", ["send", "policy"])
@pytest.mark.parametrize("terminal_error", [None, "max_tool_turns", "service"])
@pytest.mark.parametrize("supports_reasoning", [None, False, True])
def test_sdk_session_is_disposable_one_turn_and_declaration_only(monkeypatch, supports_reasoning,
                                                               terminal_error, error_at):
    monkeypatch.setitem(sys.modules, "copilot.tools", NS(Tool=Wire))
    async def run():
        imported, created, cleanup = [], [], []
        policy_calls = 0
        def finish(where):
            if terminal_error is not None and error_at == where:
                callback[0]({"type": "session.error", "data": {"errorType": terminal_error,
                             "message": "do-not-print"}})
        async def import_history(data):
            imported.append(data)
        async def send(data):
            assert data.messages == [] and data.max_tool_turns == 1
            callback[0]({"type": "assistant.turn_start"})
            callback[0]({"type": "assistant.message", "data": {"content": "", "toolRequests": [
                {"toolCallId": "c", "name": "bash", "arguments": {"command": "pwd"}}]}})
            callback[0]({"type": "assistant.usage", "data": {"inputTokens": 2, "outputTokens": 1}})
            finish("send")
        async def abort():
            cleanup.append("abort")
        async def delete(sid):
            cleanup.append(sid)
        callback = []
        def on(handler):
            callback.append(handler)
            return lambda: cleanup.append("unsubscribe")
        async def policy():
            nonlocal policy_calls
            policy_calls += 1
            if policy_calls == 2:
                finish("policy")
            return {"failClosed": False, "managedKeys": [], "bypassPermissionsDisabled": False}
        async def models():
            supports = None if supports_reasoning is None else NS(reasoning_effort=supports_reasoning)
            return [NS(id="test", capabilities=NS(supports=supports))]
        async def create(**kwargs):
            created.append(kwargs)
            return NS(session_id="disposable", on=on, abort=abort,
                      rpc=NS(history=NS(import_conversation=import_history), send_messages=send,
                             managed_settings=NS(get=policy)))
        request = {"prompt": "unchanged prompt", "model": "test", "effort": "low",
                   "items": [{"role": "user", "content": "hello"}],
                   "tools": [{"name": "bash", "description": "unchanged description",
                              "parameters": {"type": "object"}}]}
        async def invoke():
            return await copilot_bridge.call(NS(create_session=create, delete_session=delete, list_models=models),
                NS(SessionHistoryImportConversationRequest=Wire, SendMessagesRequest=Wire), request, lambda msg: None)
        if terminal_error == "service":
            with pytest.raises(copilot.CopilotError):
                await invoke()
        else:
            result = await invoke()
            assert result["output"]["tool_calls"][0]["id"] == "c"
        params = created[0]
        assert params.get("inference") == ({"reasoning_effort": "low"} if supports_reasoning else None)
        assert params["system_message"] == {"mode": "replace", "content": request["prompt"]}
        assert params["tools"]["available_tools"] == ["custom:bash"]
        tool = params["tools"]["definitions"][0]
        assert tool.handler is None and tool.description == "unchanged description"
        assert params["execution"]["max_tool_turns"] == 1
        assert params["execution"]["autopilot"]["continuation_enabled"] is False
        assert params["state"]["infinite_sessions"]["enabled"] is False
        assert not params["enable_config_discovery"] and params["github"]["fetch_managed_settings"]
        assert cleanup == ["unsubscribe", "abort", "disposable"]
        assert imported[0]["events"][0]["data"]["content"] == "hello"
    asyncio.run(run())


def test_provider_real_freehand_loop_executes_bash_and_sees_edited_transcript(tmp_path, monkeypatch):
    sent = []
    class Bridge:
        def request(self, operation, data, **kwargs):
            sent.append(copy.deepcopy(data))
            assert operation == "call" and data["tools"][0]["name"] == "bash"
            if len(sent) == 1:
                output = {"role": "assistant", "content": "", "tool_calls": [{"id": "one", "type": "function",
                    "function": {"name": "bash", "arguments": json.dumps({"command": "echo done > result.txt",
                                                                          "description": "Write result"})}}]}
            else:
                assert any(i.get("role") == "tool" and "exit 0" in i["content"] for i in data["items"])
                output = {"role": "assistant", "content": "done"}
            return {"output": output, "usage": {"input_tokens": 30, "output_tokens": 4}, "status": "completed"}
    monkeypatch.setattr(copilot, "Bridge", Bridge)
    h = make_session(tmp_path, providers.Copilot.api_base, provider="copilot", model="test")
    agent = Agent(h)
    assert agent.run() == 0
    assert (tmp_path / "work" / "result.txt").read_text() == "done\n"
    assert meta(h)["bash_calls"] == 1 and meta(h)["model_calls"] == 2
    assert agent.meta["auth"] == "copilot"
    assert transcript(h)[-2]["content"] == "done" or any(i.get("content") == "done" for i in transcript(h))
    assert sent[0]["prompt"] == sent[1]["prompt"]


def test_copilot_transcripts_convert_to_other_providers():
    items = [{"role": "user", "content": "hello"}]
    for target in (providers.CHAT, providers.RESPONSES, providers.ANTHROPIC):
        converted = providers.convert(items, providers.COPILOT, target)
        assert providers.convert(converted, target, providers.COPILOT) == items


def fake_process(monkeypatch, script):
    real = subprocess.Popen
    seen = []
    def start(args, **kwargs):
        seen.append(kwargs["env"])
        return real([sys.executable, "-u", "-c", script], **kwargs)
    monkeypatch.setattr(copilot.subprocess, "Popen", start)
    return seen


real_available = copilot.available


def packaged_app(monkeypatch, tmp_path, launcher, answer):
    """A packaged app with one trusted `freehand` script; *answer* is what its interpreter reports."""
    python = tmp_path / "tool env" / "python"
    python.parent.mkdir()
    python.write_text("")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "freehand").write_text(launcher.format(python=python))
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setattr(copilot, "INSTALL_DIRS", (str(bin_dir),))
    monkeypatch.setattr(copilot, "_checked", {})
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(copilot, "available", real_available)       # the autouse fixture says yes
    checks = []

    def run(command, **kwargs):
        checks.append(command)
        return subprocess.CompletedProcess(command, 0 if answer else 1, stdout=f"{answer}\n")

    monkeypatch.setattr(copilot.subprocess, "run", run)
    return str(python), checks


@pytest.mark.parametrize("launcher", ["#!{python}\n", "#!/bin/sh\n'''exec' \"{python}\" \"$0\" \"$@\"\n"])
def test_packaged_app_runs_the_adapter_on_the_installed_sdk(monkeypatch, tmp_path, launcher):
    python, checks = packaged_app(monkeypatch, tmp_path, launcher, freehand.__version__)
    assert copilot.available() and copilot.interpreter() == python
    assert len(checks) == 1                             # a found installation is not asked again
    started = []

    def start(command, **kwargs):
        started.append(command)
        raise OSError

    monkeypatch.setattr(copilot.subprocess, "Popen", start)
    with pytest.raises(copilot.CopilotError, match="Could not start"):
        copilot.Bridge().start()
    assert started == [[python, "-I", "-u", "-c", copilot.pylaunch.BOOT, "freehand.copilot_bridge"]]


@pytest.mark.parametrize("answer,expected", [
    ("", "Install Copilot support"),
    ("0.0.1", "is version 0.0.1, but this app is .* uv tool upgrade freehand-ai"),
    ("999.0.0", "is version 999.0.0, but this app is .* Update the desktop app"),
])
def test_packaged_app_without_a_matching_sdk_says_what_to_do(monkeypatch, tmp_path, answer, expected):
    packaged_app(monkeypatch, tmp_path, "#!{python}\n", answer)
    assert not copilot.available()
    with pytest.raises(copilot.CopilotError, match=expected):
        copilot.Bridge().start()


def test_packaged_app_looks_past_an_installation_of_another_version(monkeypatch, tmp_path):
    python, _ = packaged_app(monkeypatch, tmp_path, "#!{python}\n", freehand.__version__)
    old = tmp_path / "old" / "python"
    old.parent.mkdir()
    old.write_text("")
    (old.parent / "freehand").write_text(f"#!{old}\n")
    monkeypatch.setattr(copilot, "INSTALL_DIRS", (str(old.parent), str(tmp_path / "bin")))
    monkeypatch.setattr(copilot.subprocess, "run", lambda command, **kwargs: subprocess.CompletedProcess(
        command, 0, stdout="0.0.1" if command[0] == str(old) else freehand.__version__))
    assert copilot.interpreter() == python


def test_desktop_ignores_project_path_and_relative_interpreters(monkeypatch, tmp_path):
    python, checks = packaged_app(monkeypatch, tmp_path, "#!{python}\n", freehand.__version__)
    monkeypatch.setattr(copilot, "INSTALL_DIRS", ())
    assert not copilot.available() and not checks  # even an absolute project directory can be on PATH
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(copilot, "INSTALL_DIRS", (str(tmp_path / "bin"),))
    (tmp_path / "bin" / "freehand").write_text("#!tool env/python\n")
    assert not copilot.available() and not checks
    monkeypatch.setenv("FREEHAND_COPILOT_PYTHON", python)
    assert copilot.interpreter() == python and not checks


def test_desktop_shares_one_probe_budget_and_does_not_restart_for_hint(monkeypatch, tmp_path):
    packaged_app(monkeypatch, tmp_path, "#!{python}\n", "")
    now, timeouts = [100.0], []
    monkeypatch.setattr(copilot.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(copilot, "installed_pythons", lambda: iter(["one", "two", "three"]))

    def run(command, *, timeout, **kwargs):
        timeouts.append(timeout)
        if len(timeouts) == 1:
            now[0] += 2
            return subprocess.CompletedProcess(command, 1, stdout="")
        now[0] += timeout
        raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(copilot.subprocess, "run", run)
    with pytest.raises(copilot.CopilotError, match="Install Copilot"):
        copilot.Bridge().start()
    assert timeouts == [5, 3]


def test_packaged_app_notices_that_the_installation_changed(monkeypatch, tmp_path):
    python, checks = packaged_app(monkeypatch, tmp_path, "#!{python}\n", freehand.__version__)
    now = [1000.0]
    monkeypatch.setattr(copilot.time, "monotonic", lambda: now[0])
    assert copilot.interpreter() == python and copilot.interpreter() == python
    assert len(checks) == 1
    monkeypatch.setattr(copilot.subprocess, "run",
                        lambda command, **kwargs: subprocess.CompletedProcess(command, 1, stdout=""))
    now[0] += copilot.RECHECK_SECONDS
    assert copilot.interpreter() is None


@pytest.mark.parametrize("original", [None, "/usr/lib/mine"])
def test_packaged_app_does_not_pass_its_library_path_to_the_adapter(monkeypatch, original):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/bundle/_internal")
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    if original:
        monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", original)
    assert copilot.child_env().get("LD_LIBRARY_PATH") == original


def test_adapter_protocol_reuses_process_and_scrubs_byok_environment(monkeypatch):
    monkeypatch.setenv("COPILOT_PROVIDER_API_KEY", "not-for-copilot")
    seen = fake_process(monkeypatch, 'import sys,json\nfor line in sys.stdin:\n'
                        ' print(json.dumps({"result": {"authenticated": True, "login": "octocat"}}), flush=True)')
    bridge = copilot.Bridge()
    try:
        assert bridge.request("status")["login"] == "octocat"
        pid = bridge.process.pid
        assert bridge.request("status")["authenticated"]
        assert bridge.process.pid == pid and len(seen) == 1
        assert "COPILOT_PROVIDER_API_KEY" not in seen[0]
    finally:
        process = bridge.process
        bridge.close()
    assert process.poll() is not None


def test_adapter_timeout_cancels_child_and_does_not_log_stderr(monkeypatch):
    fake_process(monkeypatch, 'import sys,time\nprint("sensitive diagnostics",file=sys.stderr)\ntime.sleep(30)')
    bridge = copilot.Bridge()
    with pytest.raises(copilot.CopilotError, match="timed out"):
        bridge.request("status", timeout=0.1)
    assert bridge.process is None


def test_adapter_cancellation_kills_child(monkeypatch):
    fake_process(monkeypatch, 'import time\ntime.sleep(30)')
    bridge = copilot.Bridge()
    def cancel():
        raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        bridge.request("status", check=cancel)
    assert bridge.process is None


def test_closing_a_stopped_adapter_with_an_unsent_request_does_not_raise(monkeypatch):
    fake_process(monkeypatch, 'pass')
    bridge = copilot.Bridge()
    bridge.start()
    proc = bridge.process
    proc.wait(30)
    proc.stdin.write("unsent\n")           # what the writing thread leaves when the adapter went away before it
    bridge.close()                          # the flush fails: EPIPE, on Windows EINVAL; a stop must not become that
    assert bridge.process is None and proc.stdin.closed and proc.stdout.closed


def test_runtime_module_imports_on_python39_syntax():
    import ast
    ast.parse(Path(copilot.__file__).read_text(), feature_version=(3, 9))


def test_web_device_login_exposes_only_verification_fields(monkeypatch, tmp_path):
    from test_server import Client
    from repl_driver import wait_until
    started = []
    def invoke(operation, *, notify=None, timeout=300, data=None):
        if operation == "login":
            started.append(data)
            notify({"login": {"url": "https://github.com/login/device", "code": "TEST-CODE"}})
        status = {"authenticated": operation != "logout", "login": "octocat"}
        copilot.remember(status)
        return status
    monkeypatch.setattr(copilot, "invoke", invoke)
    client = Client(tmp_path / "project")
    try:
        # Without agreement nothing starts: the page is told where the sign-in would be kept and asks first.
        for body in ({"service": "copilot"}, {"service": "copilot", "allow_plaintext": "true"}):
            code, result = client.request("/api/login", body)
            assert code == 200 and result["signin"]["consent"] == str(copilot.storage())
            assert result["signin"]["code"] is None and not started and not client.hub.signin
        code, result = client.request("/api/login", {"service": "copilot", "allow_plaintext": True})
        assert code == 200 and result["signin"]["code"] == "TEST-CODE" and started == [{"allow_plaintext": True}]
        wait_until(lambda: client.hub.signin.get("done"), what="Copilot sign-in")
        settings = client.request("/api/settings")[1]
        row = next(r for r in settings["credentials"] if r["id"] == "copilot")
        assert row["present"] and row["detail"] == "octocat"
        assert client.request("/api/provider", {"service": "copilot"})[0] == 200
        assert session.read_settings()["provider"] == "copilot"
        assert client.request("/api/logout", {"service": "copilot"})[0] == 200
        assert not copilot.ready()
    finally:
        client.close()


def test_large_transcript_write_is_cancellable(monkeypatch):
    fake_process(monkeypatch, 'import time\ntime.sleep(30)')
    bridge = copilot.Bridge()
    with pytest.raises(copilot.CopilotError, match="timed out"):
        bridge.request("call", {"items": ["x" * 2_000_000]}, timeout=0.1)
    assert bridge.process is None


def test_authentication_change_restarts_existing_sdk_process(monkeypatch):
    fake_process(monkeypatch, 'import sys,json\nfor line in sys.stdin:\n'
                 ' print(json.dumps({"result": {"authenticated": True}}), flush=True)')
    bridge = copilot.Bridge()
    try:
        bridge.request("status")
        previous = bridge.process
        copilot.remember({"authenticated": True, "login": "another-user"})
        bridge.request("status")
        assert bridge.process.pid != previous.pid
        assert previous.poll() is not None
    finally:
        bridge.close()


def test_refusal_does_not_execute_tool_calls():
    async def run():
        turn = copilot_bridge.Turn(lambda msg: None)
        turn.event({"type": "assistant.turn_start"})
        turn.event({"type": "assistant.usage", "data": {"contentFilterTriggered": True}})
        turn.event({"type": "assistant.message", "data": {"content": "", "toolRequests": [
            {"toolCallId": "c", "name": "bash", "arguments": {"command": "pwd"}}]}})
        result = turn.result("test")
        assert result["refusal"] == {"type": "content_filter"} and result["output"] == {}
    asyncio.run(run())


def device_login(steps, allow_plaintext):
    """Run the adapter's login against a scripted runtime: *steps* are what successive advances return."""
    calls, emitted, pending = [], [], list(steps)
    def step(data):
        return NS(to_dict=lambda: data)
    async def begin(request):
        calls.append(("begin", request.host))
        return NS(flow_id="flow", step=step({"kind": "device-code", "verificationUri":
                  "https://github.com/login/device", "userCode": "TEST-CODE"}))
    async def advance(request):
        calls.append(("advance", request.flow_id, request.allow_plaintext))
        if isinstance(pending[0], Exception):
            raise pending.pop(0)
        return step(pending.pop(0))
    async def cancel(request):
        calls.append(("cancel", request.flow_id))
    async def connection():
        return "connection"
    async def status():
        return NS(is_authenticated=True, login="octocat")
    def internal(conn):
        assert conn == "connection"
        return NS(account=NS(device_code_login=NS(_begin=begin, _advance=advance, _cancel=cancel)))
    sdk = NS(AccountDeviceCodeLoginBeginRequest=Wire, AccountDeviceCodeLoginAdvanceRequest=Wire,
             AccountDeviceCodeLoginRequest=Wire)
    client = NS(_started_client=connection, get_auth_status=status)
    try:
        return asyncio.run(copilot_bridge.login(client, sdk, internal, emitted.append, allow_plaintext)), calls, emitted
    except Exception as exc:
        return exc, calls, emitted


CONSENT = {"kind": "completed", "result": {"status": "needs-plaintext-consent"}}
DONE = {"kind": "completed", "result": {"status": "completed"}}


def test_sdk_device_login_stores_the_sign_in_only_after_consent(isolated_home):
    # Issue #344: mode="empty" turns the runtime's keychain off, so every device login ends in this question.
    result, calls, emitted = device_login([CONSENT, DONE], True)
    assert result == {"authenticated": True, "login": "octocat"}
    assert emitted == [{"login": {"url": "https://github.com/login/device", "code": "TEST-CODE"}}]
    # A finished flow is not cancelled: the real runtime has closed it and fails that request.
    assert calls == [("begin", "https://github.com"), ("advance", "flow", None), ("advance", "flow", True)]
    # A runtime that can store the sign-in securely is never told to use a file.
    assert device_login([DONE], True)[1] == [("begin", "https://github.com"), ("advance", "flow", None)]


def test_sdk_device_login_without_consent_says_what_is_missing(isolated_home):
    error, calls, _ = device_login([CONSENT, DONE], False)
    assert isinstance(error, copilot.CopilotError)
    assert str(copilot.storage()) in str(error) and "keychain turned off" in str(error)
    assert "Check your system keychain" not in str(error)
    assert calls == [("begin", "https://github.com"), ("advance", "flow", None), ("cancel", "flow")]
    # The runtime asking again after an answer must not loop.
    error, calls, _ = device_login([CONSENT, CONSENT, DONE], True)
    assert isinstance(error, copilot.CopilotError) and [c[2] for c in calls if c[0] == "advance"] == [None, True]


@pytest.mark.parametrize("ending, words", [
    ({"kind": "error"}, "failed or expired"),
    ({"kind": "completed", "result": {"status": "declined"}}, "declined"),
    ({"kind": "completed", "result": {"status": "needs-account-selection"}}, "several GitHub accounts"),
    ({"kind": "input-required"}, "cannot answer")])
def test_sdk_device_login_never_makes_other_decisions(ending, words, isolated_home):
    error, calls, _ = device_login([ending, DONE], True)
    assert isinstance(error, copilot.CopilotError) and words in str(error)
    assert calls == [("begin", "https://github.com"), ("advance", "flow", None), ("cancel", "flow")]


def test_sdk_device_login_names_an_expired_code_without_repeating_the_runtime(isolated_home):
    # Seen with the real runtime: an expired code fails the advance request instead of returning an error step.
    expired = RuntimeError("Request account.deviceCodeLogin.advance failed: Device code expired before authorization "
                           "completed secret-detail")
    error, calls, _ = device_login([expired], True)
    assert isinstance(error, copilot.CopilotError) and "device code expired" in str(error)
    assert "secret-detail" not in str(error) and error.__cause__ is None
    assert calls == [("begin", "https://github.com"), ("advance", "flow", None), ("cancel", "flow")]
    # Anything else stays the adapter's general failure, and a failure while saving is not called an expiry.
    for steps in ([RuntimeError("connection reset secret-detail")], [CONSENT, RuntimeError("expired secret-detail")]):
        error, calls, _ = device_login(steps, True)
        assert isinstance(error, RuntimeError) and calls[-1] == ("cancel", "flow")


def test_login_request_carries_the_storage_decision_to_the_adapter_process(monkeypatch, isolated_home):
    fake_process(monkeypatch, 'import sys,json\nfor line in sys.stdin:\n request = json.loads(line)\n'
                 ' print(json.dumps({"result": {"authenticated": True, "login": json.dumps(request)}}), flush=True)')
    received = json.loads(copilot.invoke("login", data={"allow_plaintext": True})["login"])
    assert received == {"operation": "login", "allow_plaintext": True} and copilot_bridge.storage_decision(received)
    assert json.loads(copilot.invoke("login")["login"]) == {"operation": "login"}


def test_adapter_passes_the_storage_decision_only_when_it_is_true():
    assert copilot_bridge.storage_decision({"operation": "login", "allow_plaintext": True}) is True
    for other in ({}, {"allow_plaintext": "yes"}, {"allow_plaintext": 1}, {"allow_plaintext": False}):
        assert copilot_bridge.storage_decision(other) is False


def test_invalid_copilot_settings_never_start_the_adapter(monkeypatch, tmp_path):
    def unexpected():
        pytest.fail("must reject custom routing before starting the SDK")
    monkeypatch.setattr(copilot, "Bridge", unexpected)
    agent = NS(cfg={"provider": "copilot", "api_base": "https://example.com"})
    with pytest.raises(providers.HTTPStatusError) as err:
        providers.Copilot().send(agent, None, "copilot")
    assert "official SDK" in err.value.body


def test_tui_copilot_login_is_offered_without_changing_other_choices(monkeypatch):
    picked, asked, said = [], [], []
    agent = NS(cfg={"provider": "copilot"})
    answers = [4, 0, 4, 1, 4, None]
    def choose(title, rows, **kwargs):
        if "sign-in in a file" in title:
            asked.append(kwargs["subtitle"])
            assert [r[0] for r in rows] == ["Continue", "Cancel"]
        else:
            assert rows[0][0] == "Continue with ChatGPT" and "Copilot" in rows[4][0]
        return answers.pop(0)
    fake = NS(agent=agent, select=choose, adopt_credentials=lambda: True, say=lambda *args: said.append(args[0]))
    monkeypatch.setattr(cli, "login_copilot", lambda args: picked.append((args.default, args.allow_plaintext)))
    assert ui.Interactive.login(fake)
    assert picked == [(True, True)] and asked == [copilot.storage_notice()]
    # Cancel, or Escape, starts nothing: no device code for a sign-in that would not be kept.
    for _ in range(2):
        ui.Interactive.login(fake)
    assert picked == [(True, True)] and len(asked) == 3 and all("nothing was saved" in s for s in said[-2:])


@pytest.mark.parametrize("snapshot", [None, {}, {"failClosed": True},
    {"failClosed": False, "managedKeys": ["permissions"]},
    {"failClosed": False, "managedKeys": ["sandbox"]},
    {"failClosed": False, "managedKeys": ["model"]},
    {"failClosed": False, "managedKeys": [], "bypassPermissionsDisabled": True}])
def test_organization_controls_fail_closed(snapshot):
    with pytest.raises(copilot.CopilotError, match="managed settings"):
        copilot_bridge.check_policy(snapshot)


@pytest.mark.parametrize("limit_first", [False, True])
def test_policy_change_during_inference_does_not_release_tool_calls(limit_first):
    async def run():
        turn = copilot_bridge.Turn(lambda msg: None)
        turn.event({"type": "assistant.turn_start"})
        turn.event({"type": "assistant.message", "data": {"toolRequests": [
            {"toolCallId": "c", "name": "bash", "arguments": {"command": "pwd"}}]}})
        turn.event({"type": "assistant.usage", "data": {"inputTokens": 2, "outputTokens": 1}})
        if limit_first:
            turn.event({"type": "session.error", "data": {"errorType": "max_tool_turns"}})
        turn.event({"type": "session.managed_settings_resolved", "data": {
            "failClosed": False, "managedKeys": ["permissions"]}})
        if not limit_first:
            turn.event({"type": "session.error", "data": {"errorType": "max_tool_turns"}})
        assert turn.done.is_set()
        with pytest.raises(copilot.CopilotError, match="managed settings"):
            turn.result("test")
    asyncio.run(run())


def test_adding_api_key_does_not_replace_copilot_default(monkeypatch, isolated_home):
    copilot.remember({"authenticated": True, "login": "octocat"})
    session.set_default_provider("copilot")
    _, other_default = cli.save_key("OpenAI", "openai-responses", "OPENAI_API_KEY", "fixture-only")
    assert other_default and session.read_settings()["provider"] == "copilot"


def test_idle_adapter_releases_native_runtime_memory(monkeypatch):
    from repl_driver import wait_until
    monkeypatch.setattr(copilot, "IDLE_SECONDS", 0.05)
    fake_process(monkeypatch, 'import sys,json\nfor line in sys.stdin:\n'
                 ' print(json.dumps({"result": {"authenticated": True}}), flush=True)')
    bridge = copilot.Bridge()
    try:
        bridge.request("status")
        process = bridge.process
        wait_until(lambda: process.poll() is not None, timeout=2, what="idle SDK process to stop")
        assert bridge.process is None
    finally:
        bridge.close()


@pytest.mark.parametrize("configured, expected", [(1048576, 200000), (None, 200000), (80000, 80000), ("80000", 80000)])
def test_active_window_reaches_the_model_and_survives_resume(tmp_path, monkeypatch, configured, expected):
    seen = []

    class Bridge:
        def request(self, operation, data, **kwargs):
            seen.append(copy.deepcopy(data["items"]))
            turn = copilot_bridge.Turn(lambda msg: None)
            if len(seen) == 1:
                turn.event({"type": "session.usage_info", "data": {"tokenLimit": 200000, "currentTokens": 171329}})
            turn.event({"type": "assistant.turn_start"})
            turn.event({"type": "session.usage_info", "agentId": "other", "data": {"tokenLimit": 256}})
            turn.event({"type": "session.usage_info", "data": {"tokenLimit": True}})
            turn.event({"type": "assistant.usage", "data": {"inputTokens": 171329, "outputTokens": 3}})
            turn.event({"type": "assistant.message", "data": {"content": "ok"}})
            return turn.result(data["model"])

    monkeypatch.setattr(copilot, "Bridge", Bridge)
    h = make_session(tmp_path, providers.Copilot.api_base, provider="copilot", model="test", context_window=configured)
    initial = (h / "config.json").read_bytes()
    first = Agent(h)
    first.start()
    assert first.submit("first")[0] == "replied"
    second = Agent(h)
    assert second.start() and second.cfg["context_window"] == expected
    assert second.submit("next")[0] == "replied"
    assert any(f"context 171,329 / {expected:,} tokens" in item.get("content", "") for item in seen[1])
    assert second.cfg["context_window"] == expected
    assert (h / "config.json").read_bytes() == initial
    (h / "config.json").write_text(json.dumps({**json.loads(initial), "model": "another", "context_window": 500000}))
    third = Agent(h)
    assert third.start() and third.cfg["context_window"] == 500000


def test_copilot_can_report_a_larger_window_on_a_later_turn(tmp_path, monkeypatch):
    limits = iter([128000, 272000])

    class Bridge:
        def request(self, operation, data, **kwargs):
            return {"output": {"role": "assistant", "content": "ok"}, "usage": {"input_tokens": 30},
                    "status": "completed", "_provider_context_window": next(limits)}

    monkeypatch.setattr(copilot, "Bridge", Bridge)
    h = make_session(tmp_path, providers.Copilot.api_base, provider="copilot", model="test", context_window=1048576)
    agent = Agent(h)
    agent.start()
    for limit in (128000, 272000):
        assert agent.submit("test")[0] == "replied"
        assert agent.cfg["context_window"] == limit


def test_window_tracks_imported_history_instead_of_disposable_summary(tmp_path, monkeypatch):
    class Bridge:
        def request(self, operation, data, **kwargs):
            return {"output": {"role": "assistant", "content": "ok"}, "usage": {"input_tokens": 6230},
                    "status": "completed", "_provider_context_window": 200000, "_provider_context_tokens": 198000}

    monkeypatch.setattr(copilot, "Bridge", Bridge)
    h = make_session(tmp_path, providers.Copilot.api_base, provider="copilot", model="test", context_window=1048576)
    agent = Agent(h)
    assert agent.run() == 0
    assert "context 198,000 / 200,000 tokens" in agent.status_line()
    assert agent.meta["input_tokens"] == 6230


def test_auto_uses_the_active_window_instead_of_an_unrelated_catalog_default(tmp_path, monkeypatch):
    monkeypatch.setattr(session, "context_window", lambda slug: 32000)
    d = session.create(tmp_path, interactive=True, overrides={"provider": "copilot", "model": "auto"})
    agent = Agent(d)
    agent.start()
    agent.meta["copilot_window"] = {"model": "auto", "limit": 200000}
    agent.provider.apply_window(agent)
    assert agent.cfg["context_window"] == 200000


def test_auto_keeps_explicit_limit_and_other_providers_keep_the_catalog(monkeypatch):
    monkeypatch.setattr(session, "context_window", lambda slug: 32000)
    cfg = {"provider": providers.COPILOT, "model_defaults": {"context_window": 4096}}
    assert session.model_changes(cfg, "auto")["context_window"] == 4096
    assert session.model_changes({"provider": providers.CHAT}, "auto")["context_window"] == 32000
    assert session.model_changes({"provider": providers.COPILOT}, "auto")["context_window"] is None


@pytest.mark.parametrize("value", [None, 0, -1, True, "200000"])
def test_unusable_sdk_window_is_not_a_measurement(value):
    turn = copilot_bridge.Turn(lambda msg: None)
    turn.event({"type": "session.usage_info", "data": {"tokenLimit": value}})
    turn.event({"type": "assistant.turn_start"})
    turn.event({"type": "assistant.usage", "data": {"contentFilterTriggered": True}})
    assert "_provider_context_window" not in turn.result("test")


def test_copilot_status_includes_new_tool_output_without_billing_it(tmp_path, monkeypatch):
    seen = []

    class Bridge:
        def request(self, operation, data, **kwargs):
            seen.append(copy.deepcopy(data["items"]))
            output = {"role": "assistant", "content": "ok"}
            if len(seen) == 1:
                output = {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "one", "type": "function", "function": {"name": "bash",
                     "arguments": json.dumps({"command": "printf '%04000d' 1"})}}]}
            return {"output": output, "usage": {"input_tokens": 30}, "status": "completed",
                    "_provider_context_window": 200000, "_provider_context_tokens": 150000}

    monkeypatch.setattr(copilot, "Bridge", Bridge)
    h = make_session(tmp_path, providers.Copilot.api_base, provider="copilot", model="test")
    agent = Agent(h)
    assert agent.run() == 0
    status = seen[1][-1]["content"]
    assert "context 151," in status and "/ 200,000 tokens" in status
    assert agent.meta["input_tokens"] == 60


def sdk_call_harness(monkeypatch, *, attribution=None, on_policy=None, on_import=None, on_attribution=None,
                     on_send=None, on_abort=None):
    monkeypatch.setitem(sys.modules, "copilot.tools", NS(Tool=Wire))
    sent, cleanup, callbacks = [], [], []

    async def import_history(data):
        if on_import:
            await on_import(callbacks[0])

    async def send(data):
        sent.append(data)
        if on_send:
            await on_send(callbacks[0])
            return
        callbacks[0]({"type": "assistant.turn_start"})
        callbacks[0]({"type": "assistant.usage", "data": {"inputTokens": 10, "outputTokens": 2}})
        callbacks[0]({"type": "assistant.message", "data": {"content": "ok"}})

    async def abort():
        cleanup.append("abort")
        if on_abort:
            await on_abort()

    async def delete(sid):
        cleanup.append(sid)

    def on(handler):
        callbacks.append(handler)
        return lambda: cleanup.append("unsubscribe")

    async def policy():
        if on_policy:
            await on_policy(callbacks[0])
        return {"failClosed": False, "managedKeys": [], "bypassPermissionsDisabled": False}

    rpc = NS(history=NS(import_conversation=import_history), send_messages=send, managed_settings=NS(get=policy))
    if attribution != "missing":
        async def get_attribution(timeout=1):
            if on_attribution:
                await on_attribution(callbacks[0])
            if isinstance(attribution, Exception):
                raise attribution
            return NS(context_attribution=attribution)
        rpc.metadata = NS(get_context_attribution=get_attribution)

    async def create(**kwargs):
        return NS(session_id="disposable", on=on, abort=abort, rpc=rpc)

    async def list_models():
        return []

    request = {"prompt": "p", "model": "test", "items": [{"role": "user", "content": "hi"}], "tools": []}
    client = NS(create_session=create, delete_session=delete, list_models=list_models)
    sdk = NS(SessionHistoryImportConversationRequest=Wire, SendMessagesRequest=Wire)
    return client, sdk, request, sent, cleanup


def test_imported_context_over_prompt_limit_fails_fast_before_send(monkeypatch):
    async def forbid_send(_emit):
        pytest.fail("must not start inference or SDK compaction once imported tokens exceed prompt_token_limit")

    info = NS(prompt_token_limit=200000, total_tokens=200001)
    client, sdk, request, sent, cleanup = sdk_call_harness(monkeypatch, attribution=info, on_send=forbid_send)
    with pytest.raises(copilot.CopilotError) as err:
        asyncio.run(copilot_bridge.call(client, sdk, request, lambda msg: None))
    assert err.value.status == 413
    assert "200,001 > 200,000" in str(err.value)
    assert sent == [] and cleanup == ["unsubscribe", "abort", "disposable"]


@pytest.mark.parametrize("attribution, usage_limit, expected_window, expected_context", [
    (NS(prompt_token_limit=200000, total_tokens=200000), None, 200000, 200000),
    (NS(prompt_token_limit=200000, total_tokens=199999), None, 200000, 199999),
    (NS(prompt_token_limit=None, total_tokens=250000), 180000, 180000, None),
    (NS(prompt_token_limit=0, total_tokens=250000), None, None, None),
    (NS(prompt_token_limit=-1, total_tokens=250000), None, None, None),
    (NS(prompt_token_limit=True, total_tokens=250000), None, None, None),
    (NS(prompt_token_limit="200000", total_tokens=250000), None, None, None),
    (NS(prompt_token_limit=200000, total_tokens=None), None, 200000, None),
    (NS(prompt_token_limit=200000, total_tokens=0), None, 200000, None),
    (NS(prompt_token_limit=200000, total_tokens=-1), None, 200000, None),
    (NS(prompt_token_limit=200000, total_tokens=True), None, 200000, None),
    (NS(prompt_token_limit=200000, total_tokens="250000"), None, 200000, None),
    (None, None, None, None),
    (RuntimeError("experimental RPC unavailable"), None, None, None),
    ("missing", None, None, None),
])
def test_context_attribution_boundaries_do_not_false_overflow(monkeypatch, attribution, usage_limit,
                                                              expected_window, expected_context):
    async def emit_usage(emit):
        if usage_limit is not None:
            emit({"type": "session.usage_info", "data": {"tokenLimit": usage_limit, "currentTokens": 100}})

    client, sdk, request, sent, cleanup = sdk_call_harness(monkeypatch, attribution=attribution, on_import=emit_usage)
    result = asyncio.run(copilot_bridge.call(client, sdk, request, lambda msg: None))
    assert len(sent) == 1 and result["output"]["content"] == "ok"
    assert result.get("_provider_context_window") == expected_window
    assert result.get("_provider_context_tokens") == expected_context
    assert cleanup == ["unsubscribe", "abort", "disposable"]


def test_background_compaction_within_limit_does_not_abort_turn(monkeypatch):
    async def on_send(emit):
        emit({"type": "assistant.turn_start"})
        emit({"type": "session.compaction_start", "data": {
            "trigger": "threshold", "execution": "background", "currentTokens": 1861, "tokenLimit": 2048}})
        emit({"type": "session.usage_info", "data": {"currentTokens": 1861, "tokenLimit": 2048}})
        emit({"type": "assistant.usage", "data": {"inputTokens": 1861, "outputTokens": 12}})
        emit({"type": "assistant.message", "data": {"content": "ok"}})
        emit({"type": "session.idle"})

    info = NS(prompt_token_limit=2048, total_tokens=1861)
    client, sdk, request, sent, cleanup = sdk_call_harness(monkeypatch, attribution=info, on_send=on_send)
    result = asyncio.run(asyncio.wait_for(copilot_bridge.call(client, sdk, request, lambda msg: None), 2))
    assert len(sent) == 1 and result["output"]["content"] == "ok"
    assert result["_provider_context_window"] == 2048 and result["_provider_context_tokens"] == 1861
    assert cleanup == ["unsubscribe", "abort", "disposable"]


@pytest.mark.parametrize("execution, tokens, attribution, detail", [
    ("turn_blocking", 2041, NS(prompt_token_limit=2048, total_tokens=2041), "limit 2,048 tokens"),
    ("turn_blocking", 3141, None, "3,141 > 2,048"),
    ("pre_prompt", 2041, NS(prompt_token_limit=2048, total_tokens=2041), "limit 2,048 tokens"),
    ("direct", 2041, NS(prompt_token_limit=2048, total_tokens=2041), "limit 2,048 tokens"),
    (None, 3141, None, "3,141 > 2,048"),
    ("future_mode", 3141, None, "3,141 > 2,048"),
])
def test_non_background_compaction_aborts_and_surfaces_overflow(monkeypatch, execution, tokens, attribution, detail):
    emitted = []

    async def on_send(emit):
        emit({"type": "assistant.turn_start"})
        payload = {"trigger": "threshold", "currentTokens": tokens, "tokenLimit": 2048}
        if execution is not None:
            payload["execution"] = execution
        emit({"type": "session.compaction_start", "data": payload})
        # Even if a late summary and reply arrive before the runtime processes abort, overflow still wins.
        emit({"type": "session.compaction_complete", "data": {"success": True, "execution": execution or "unknown"}})
        emit({"type": "assistant.message_delta", "data": {"deltaContent": "post-summary"}})
        emit({"type": "assistant.usage", "data": {"inputTokens": 11, "outputTokens": 4}})
        emit({"type": "assistant.message", "data": {"content": "post-summary"}})
        emit({"type": "session.idle"})

    client, sdk, request, sent, cleanup = sdk_call_harness(monkeypatch, attribution=attribution, on_send=on_send)
    with pytest.raises(copilot.CopilotError) as err:
        asyncio.run(asyncio.wait_for(copilot_bridge.call(client, sdk, request, emitted.append), 2))
    assert err.value.status == 413 and detail in str(err.value)
    assert len(sent) == 1 and emitted == []
    assert cleanup == ["unsubscribe", "abort", "disposable"]


@pytest.mark.parametrize("stage", [
    "pending_import", "failing_import", "import_before_blocking_attribution",
    "pending_attribution", "blocking_send",
])
def test_compaction_interrupts_every_stage_and_prefers_overflow(monkeypatch, stage):
    blocked = asyncio.Event()
    compaction = {"type": "session.compaction_start",
                  "data": {"trigger": "threshold", "execution": "turn_blocking",
                           "currentTokens": 210000, "tokenLimit": 200000}}

    async def on_import(emit):
        emit({"type": "session.usage_info", "data": {"tokenLimit": 200000, "currentTokens": 190000}})
        if stage == "pending_import":
            emit(compaction)
            await blocked.wait()
        elif stage == "failing_import":
            emit(compaction)
            raise RuntimeError("import rpc failed after compaction event")
        elif stage == "import_before_blocking_attribution":
            emit(compaction)

    async def on_attribution(emit):
        if stage in ("pending_import", "failing_import", "import_before_blocking_attribution"):
            await blocked.wait()
        elif stage == "pending_attribution":
            emit(compaction)
            await blocked.wait()

    async def on_send(emit):
        if stage == "blocking_send":
            emit(compaction)
            await blocked.wait()

    attribution = None if "attribution" in stage or "import" in stage else "missing"
    client, sdk, request, sent, cleanup = sdk_call_harness(
        monkeypatch, attribution=attribution, on_import=on_import, on_attribution=on_attribution, on_send=on_send)
    with pytest.raises(copilot.CopilotError) as err:
        asyncio.run(asyncio.wait_for(copilot_bridge.call(client, sdk, request, lambda msg: None), 0.5))
    assert err.value.status == 413 and "210,000 > 200,000" in str(err.value)
    assert len(sent) == (0 if "import" in stage or stage == "pending_attribution" else 1)
    assert cleanup == ["unsubscribe", "abort", "disposable"]


@pytest.mark.parametrize("phase", ["pending_send_after_idle", "done_wait"])
def test_compaction_interrupts_pending_send_after_idle_and_done_wait(monkeypatch, phase):
    ready = asyncio.Event()
    blocked = asyncio.Event()
    emit_ref = []
    real_turn = copilot_bridge.Turn
    if phase == "done_wait":
        class SyncedTurn(real_turn):
            def __init__(self, emit):
                super().__init__(emit)
                real_wait = self.done.wait

                async def wait():
                    ready.set()
                    return await real_wait()

                self.done.wait = wait

        monkeypatch.setattr(copilot_bridge, "Turn", SyncedTurn)

    async def on_import(emit):
        emit_ref.append(emit)
        emit({"type": "session.usage_info", "data": {"tokenLimit": 200000, "currentTokens": 190000}})

    async def on_send(emit):
        if phase == "pending_send_after_idle":
            emit({"type": "assistant.turn_start"})
            emit({"type": "session.idle"})
            loop = asyncio.get_running_loop()
            loop.call_soon(lambda: loop.call_soon(ready.set))
            await blocked.wait()

    client, sdk, request, sent, cleanup = sdk_call_harness(
        monkeypatch, attribution="missing", on_import=on_import, on_send=on_send)

    async def run():
        task = asyncio.create_task(copilot_bridge.call(client, sdk, request, lambda msg: None))
        await asyncio.wait_for(ready.wait(), 0.5)
        emit_ref[0]({"type": "session.compaction_start", "data": {"execution": "turn_blocking"}})
        emit_ref[0]({"type": "session.error", "data": {"statusCode": 500, "message": "secret-abort-detail"}})
        with pytest.raises(copilot.CopilotError) as err:
            await asyncio.wait_for(task, 0.5)
        assert err.value.status == 413
        assert "limit 200,000 tokens" in str(err.value)
        assert "secret-abort-detail" not in str(err.value)

    asyncio.run(run())
    assert len(sent) == 1 and cleanup == ["unsubscribe", "abort", "disposable"]


def test_later_managed_policy_or_service_events_do_not_overwrite_overflow(monkeypatch):
    async def on_send(emit):
        emit({"type": "session.compaction_start", "data": {
            "trigger": "threshold", "execution": "turn_blocking", "currentTokens": 205000, "tokenLimit": 200000}})
        emit({"type": "session.managed_settings_resolved", "data": {
            "bypassPermissionsDisabled": False, "deviceManaged": False, "failClosed": True,
            "managedKeys": [], "serverManaged": False, "source": "none"}})
        emit({"type": "session.error", "data": {"statusCode": 500, "message": "secret"}})

    client, sdk, request, _, cleanup = sdk_call_harness(monkeypatch, attribution="missing", on_send=on_send)
    with pytest.raises(copilot.CopilotError) as err:
        asyncio.run(asyncio.wait_for(copilot_bridge.call(client, sdk, request, lambda msg: None), 0.5))
    assert err.value.status == 413 and "205,000 > 200,000" in str(err.value)
    assert cleanup == ["unsubscribe", "abort", "disposable"]


@pytest.mark.parametrize("boundary", ["policy_to_import", "import_to_attribution", "attribution_to_send"])
@pytest.mark.parametrize("status, event", [
    (403, {"type": "session.managed_settings_resolved",
           "data": {"bypassPermissionsDisabled": False, "deviceManaged": False, "failClosed": True,
                    "managedKeys": [], "serverManaged": False, "source": "none"}}),
    (413, {"type": "session.compaction_start",
           "data": {"trigger": "threshold", "execution": "turn_blocking",
                    "currentTokens": 2041, "tokenLimit": 2048}}),
])
def test_queued_rejection_before_scheduled_rpc_starts_skips_rpc(monkeypatch, boundary, status, event):
    async def queue_rejection(emit):
        loop = asyncio.get_running_loop()
        asyncio.current_task().add_done_callback(lambda _: loop.call_soon(emit, event))

    started = []

    async def record_unexpected_rpc(_emit):
        started.append(boundary)

    on_policy = queue_rejection if boundary == "policy_to_import" else None
    on_import = (record_unexpected_rpc if boundary == "policy_to_import"
                 else queue_rejection if boundary == "import_to_attribution" else None)
    on_attribution = (record_unexpected_rpc if boundary in ("policy_to_import", "import_to_attribution")
                      else queue_rejection)
    info = NS(prompt_token_limit=2048, total_tokens=1500)
    client, sdk, request, sent, cleanup = sdk_call_harness(
        monkeypatch, attribution=info, on_policy=on_policy, on_import=on_import,
        on_attribution=on_attribution, on_send=record_unexpected_rpc)
    with pytest.raises(copilot.CopilotError) as err:
        asyncio.run(asyncio.wait_for(copilot_bridge.call(client, sdk, request, lambda msg: None), 0.5))
    assert err.value.status == status
    assert started == [] and sent == []
    assert cleanup == ["unsubscribe", "abort", "disposable"]


def test_earlier_policy_rejection_still_fails_closed_before_overflow(monkeypatch):
    async def on_import(emit):
        emit({"type": "session.managed_settings_resolved", "data": {
            "bypassPermissionsDisabled": False, "deviceManaged": True, "failClosed": False,
            "managedKeys": ["permissions"], "serverManaged": False, "source": "device"}})
        emit({"type": "session.compaction_start", "data": {
            "trigger": "threshold", "execution": "turn_blocking", "currentTokens": 205000, "tokenLimit": 200000}})

    client, sdk, request, sent, cleanup = sdk_call_harness(monkeypatch, attribution="missing", on_import=on_import)
    with pytest.raises(copilot.CopilotError) as err:
        asyncio.run(asyncio.wait_for(copilot_bridge.call(client, sdk, request, lambda msg: None), 0.5))
    assert err.value.status == 403 and "managed settings" in str(err.value)
    assert sent == [] and cleanup == ["unsubscribe", "abort", "disposable"]


def test_cancellation_during_abort_cleanup_still_deletes_session(monkeypatch):
    abort_started = asyncio.Event()
    blocked = asyncio.Event()

    async def on_send(emit):
        emit({"type": "session.compaction_start", "data": {
            "execution": "turn_blocking", "currentTokens": 205000, "tokenLimit": 200000}})
        await blocked.wait()

    async def hold_abort():
        abort_started.set()
        await blocked.wait()

    client, sdk, request, _, cleanup = sdk_call_harness(
        monkeypatch, attribution="missing", on_send=on_send, on_abort=hold_abort)

    async def run():
        task = asyncio.create_task(copilot_bridge.call(client, sdk, request, lambda msg: None))
        await asyncio.wait_for(abort_started.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
        assert [t for t in asyncio.all_tasks() if t is not asyncio.current_task()] == []

    asyncio.run(run())
    assert cleanup == ["unsubscribe", "abort", "disposable"]


def test_subagent_compaction_events_do_not_abort_main_turn(monkeypatch):
    async def on_send(emit):
        emit({"type": "session.compaction_start", "agentId": "sub-1",
              "data": {"execution": "turn_blocking", "currentTokens": 250000, "tokenLimit": 200000}})
        emit({"type": "assistant.turn_start"})
        emit({"type": "session.compaction_start", "agentId": "sub-2",
              "data": {"execution": "turn_blocking", "currentTokens": 250000, "tokenLimit": 200000}})
        emit({"type": "assistant.usage", "data": {"inputTokens": 25, "outputTokens": 4}})
        emit({"type": "assistant.message", "data": {"content": "done"}})

    client, sdk, request, sent, cleanup = sdk_call_harness(monkeypatch, attribution="missing", on_send=on_send)
    result = asyncio.run(asyncio.wait_for(copilot_bridge.call(client, sdk, request, lambda msg: None), 0.5))
    assert len(sent) == 1 and result["output"]["content"] == "done"
    assert cleanup == ["unsubscribe", "abort", "disposable"]


TYPED_COMPACTION_EVENTS = """
import importlib.util, sys
if importlib.util.find_spec("copilot") is None:
    sys.exit(77)
sys.path.insert(0, sys.argv[1])
from copilot.session_events import SessionEvent
from freehand import copilot_bridge

def make_event(kind, data, **extra):
    return SessionEvent.from_dict({
        "id": "00000000-0000-0000-0000-000000000001",
        "timestamp": "2026-12-21T00:00:00Z",
        "parentId": None,
        "type": kind,
        "data": data,
        **extra,
    })

turn = copilot_bridge.Turn(lambda msg: None)
turn.event(make_event("session.compaction_start", {
    "trigger": "threshold", "execution": "background", "currentTokens": 1861, "tokenLimit": 2048}))
assert turn.error is None and not turn.done.is_set()
turn.event(make_event("session.compaction_start", {
    "trigger": "threshold", "execution": "turn_blocking", "currentTokens": 2500, "tokenLimit": 2048},
    agentId="subagent-1"))
assert turn.error is None and not turn.done.is_set()
turn.event(make_event("session.compaction_start", {
    "trigger": "threshold", "execution": "turn_blocking", "currentTokens": 2041, "tokenLimit": 2048}))
assert turn.error is not None and turn.error.status == 413 and turn.failed.is_set()
turn.event(make_event("session.managed_settings_resolved", {
    "bypassPermissionsDisabled": False, "deviceManaged": False, "failClosed": True,
    "managedKeys": [], "serverManaged": False, "source": "none"}))
assert turn.error.status == 413
"""


def test_pinned_sdk_typed_events_preserve_compaction_execution_and_overflow_priority(tmp_path):
    src = str(Path(__file__).resolve().parents[1] / "src")
    done = subprocess.run([sys.executable, "-I", "-c", TYPED_COMPACTION_EVENTS, src], cwd=tmp_path,
                          capture_output=True, text=True, timeout=60)
    if done.returncode == 77:
        pytest.skip("The optional Copilot SDK is not installed")
    assert done.returncode == 0, done.stderr[-2000:]


@pytest.mark.parametrize("trigger", ["attribution", "compaction_event"])
def test_copilot_overflow_stops_turn_at_context_full_without_retrying(tmp_path, monkeypatch, trigger):
    calls, cleanups = 0, []

    class Bridge:
        def request(self, operation, data, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                info = NS(prompt_token_limit=200000, total_tokens=195000)
                client, sdk, _, _, cleanup = sdk_call_harness(monkeypatch, attribution=info)
            elif trigger == "attribution":
                info = NS(prompt_token_limit=200000, total_tokens=205000)
                client, sdk, _, _, cleanup = sdk_call_harness(monkeypatch, attribution=info)
            else:
                async def compact(emit):
                    emit({"type": "session.compaction_start", "data": {
                        "execution": "turn_blocking", "currentTokens": 205000, "tokenLimit": 200000}})
                    emit({"type": "session.managed_settings_resolved", "data": {
                        "bypassPermissionsDisabled": False, "deviceManaged": False, "failClosed": True,
                        "managedKeys": [], "serverManaged": False, "source": "none"}})
                client, sdk, _, _, cleanup = sdk_call_harness(monkeypatch, attribution="missing", on_send=compact)
            cleanups.append(cleanup)
            return asyncio.run(asyncio.wait_for(copilot_bridge.call(client, sdk, data, lambda msg: None), 2))

    monkeypatch.setattr(copilot, "Bridge", Bridge)
    h = make_session(tmp_path, providers.Copilot.api_base, provider="copilot", model="test",
                     context_window=1048576, request_max_retries=3, stream_max_retries=3)
    agent = Agent(h)
    agent.start()
    assert agent.submit("first")[0] == "replied"
    assert agent.cfg["context_window"] == 200000
    status, summary = agent.submit("second")
    assert status == "context_full"
    assert "200,000" in summary and "195,000" in summary
    assert calls == 2
    assert cleanups == [["unsubscribe", "abort", "disposable"], ["unsubscribe", "abort", "disposable"]]
