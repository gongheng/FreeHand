"""Provider HTTP headers on the wire, including the standalone runtime copied into containers."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from fake_providers import FakeChat, _Server
from fakes import FakeResponses, make_session, meta, say, send_json
from freehand import __version__, cli
from freehand.runtime import agent as runtime, auth, providers


@pytest.mark.parametrize("provider", ["openai-chat", "openai-responses"])
@pytest.mark.parametrize("stream", [False, True], ids=["json", "sse"])
@pytest.mark.parametrize("standalone", [False, True], ids=["package", "standalone"])
def test_provider_http_user_agent_passes_gateway_check(tmp_path, monkeypatch, provider, stream, standalone):
    if provider == "openai-chat":
        entry = {"content": "ok"}
        srv = FakeChat([entry if stream else ("json", entry)])
    else:
        srv = FakeResponses([[say("ok")]])
    handler_class = srv.httpd.RequestHandlerClass
    original_post = handler_class.do_POST

    def check_user_agent(handler):
        # Simulate the reported gateway rule without contacting Cloudflare or a real model API.
        if handler.headers.get("User-Agent", "").startswith("Python-urllib/"):
            handler.rfile.read(int(handler.headers.get("Content-Length") or 0))
            handler.send_response(403)
            handler.end_headers()
            handler.wfile.write(b"error code: 1010")
        else:
            original_post(handler)

    monkeypatch.setattr(handler_class, "do_POST", check_user_agent)
    try:
        h = make_session(tmp_path, srv.url + "/v1", provider=provider, stream=stream)
        if standalone:
            result = subprocess.run([sys.executable, "-I", str(h / "src" / "agent.py")],
                                    env={**os.environ, "FREEHAND_SESSION": str(h)},
                                    capture_output=True, text=True, timeout=20)
            assert result.returncode == 0, result.stderr
        else:
            assert runtime.Agent(h).run() == 0
    finally:
        srv.close()
    assert meta(h)["finish_summary"] == "ok"
    assert len(srv.headers) == 1
    headers = {k.lower(): v for k, v in srv.headers[0].items()}
    assert headers["user-agent"] == f"freehand/{__version__}"
    assert headers["content-type"] == "application/json"
    path = "/chat/completions" if provider == "openai-chat" else "/responses"
    assert srv.paths == ["/v1" + path]


@pytest.mark.parametrize("header_name", [None, "User-Agent", "user-agent", "USER-AGENT", "uSeR-aGeNt"])
def test_post_user_agent_preserves_explicit_headers_and_uses_running_version(tmp_path, header_name):
    received = []

    def respond(handler, index, body):
        received.append(handler.headers.get_all("User-Agent"))
        send_json(handler, 200, {"ok": True})

    srv = _Server(respond)
    headers = {"Content-Type": "application/json", "X-Test-Header": "unchanged"}
    expected = f"freehand/{runtime.VERSION}"
    if header_name:
        headers[header_name] = expected = "custom-client/1.0"
    original_headers = dict(headers)
    agent = runtime.Agent(tmp_path / "session")
    # Resuming a session from an older release must not misidentify the running client.
    agent.meta["version"] = "0.0.0"
    body = {"model": "fake", "stream": False}
    try:
        assert providers._post(agent, srv.url, headers, body, None) == {"ok": True}
    finally:
        srv.close()
    assert received == [[expected]]
    assert headers == original_headers
    assert srv.headers[0]["x-test-header"] == "unchanged"
    assert srv.headers[0]["content-type"] == "application/json"
    assert srv.requests == [body]


def test_post_user_agent_does_not_hide_unrelated_forbidden_errors(tmp_path):
    def respond(handler, index, body):
        send_json(handler, 403, {"error": {"message": "permission denied"}})

    srv = _Server(respond)
    try:
        with pytest.raises(providers.HTTPStatusError) as error:
            providers._post(runtime.Agent(tmp_path / "session"), srv.url, {}, {}, None)
    finally:
        srv.close()
    assert error.value.status == 403 and "permission denied" in error.value.body
    assert len(srv.requests) == 1
    assert srv.headers[0]["user-agent"] == f"freehand/{__version__}"


@pytest.mark.parametrize("effort", ["none", "low"])
def test_mistral_hosted_deepseek_passes_strict_schema_and_tool_round_trip(tmp_path, monkeypatch, effort):
    def strict_reply(body):
        if "thinking" in body:
            return ("error", 422, {"detail": [{"type": "extra_forbidden", "loc": ["body", "thinking"]}]})
        assert body["reasoning_effort"] == effort
        return {"tool_calls": [("bash", {"command": "echo freehand-check"})]}

    srv = FakeChat([strict_reply, {"content": "ok"}])
    post = providers._post

    def local_post(agent, url, *args, **kwargs):
        assert url == "https://api.mistral.ai/v1/chat/completions"
        return post(agent, srv.url + "/v1/chat/completions", *args, **kwargs)

    monkeypatch.setattr(providers, "_post", local_post)
    try:
        h = make_session(tmp_path, "https://api.mistral.ai/v1", provider="openai-chat",
                         model="deepseek-v4-1-flash-1017", reasoning_effort=effort)
        assert runtime.Agent(h).run() == 0
    finally:
        srv.close()
    assert meta(h)["finish_summary"] == "ok"
    assert len(srv.requests) == 2
    assert all("thinking" not in request and request["reasoning_effort"] == effort for request in srv.requests)
    messages = srv.requests[1]["messages"]
    tool = next(m for m in messages if m["role"] == "tool")
    call = next(m for m in messages if m.get("tool_calls"))["tool_calls"][0]
    assert tool["tool_call_id"] == call["id"] and "freehand-check" in tool["content"]



@pytest.fixture
def gateway():
    """Refuses urllib's own User-Agent the way the reported gateway does (403, error 1010); answers the rest."""
    seen: list[tuple[str, str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def answer(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            agent = self.headers.get("User-Agent", "")
            seen.append((self.command, self.path, agent))
            refused = agent.startswith("Python-urllib/")
            body = b"error code: 1010" if refused else b'{"data": [{"id": "m1"}]}'
            self.send_response(403 if refused else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = answer

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}", seen
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_model_list_and_sign_in_requests_pass_the_gateway_check(gateway):
    url, seen = gateway
    assert auth.get_json(f"{url}/v1/models", "key") == {"data": [{"id": "m1"}]}
    assert auth.post_form(f"{url}/oauth/token", {"grant_type": "refresh_token"}) == {"data": [{"id": "m1"}]}
    assert seen == [("GET", "/v1/models", f"freehand/{__version__}"),
                    ("POST", "/oauth/token", f"freehand/{__version__}")]


def test_standalone_auth_requests_pass_the_gateway_check(gateway):
    url, seen = gateway
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import auth; "
            "auth.get_json(sys.argv[2] + '/v1/models'); auth.post_form(sys.argv[2] + '/oauth/token', {})")
    result = subprocess.run([sys.executable, "-I", "-c", code, str(Path(auth.__file__).parent), url],
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    # Copied into a container the runtime has no package around it to ask for the version.
    assert [agent for _, _, agent in seen] == ["freehand", "freehand"]


def test_reasoning_check_sends_the_user_agent(tmp_path):
    srv = FakeResponses([[say("17:45")], [say("17:45")]])
    try:
        cli.reasoning_round_trip("key", "m", srv.url + "/v1")
    finally:
        srv.close()
    agents = [{k.lower(): v for k, v in h.items()}.get("user-agent") for h in srv.headers]
    assert agents == [f"freehand/{__version__}"] * 2
