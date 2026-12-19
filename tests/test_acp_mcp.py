"""Client-injected MCP connections never become global config or survive their ACP owner."""
from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from freehand import acp_mcp, mcp, session

pytestmark = pytest.mark.skipif(os.name == "nt", reason="ACP needs Unix sockets; not available on Windows yet")


@contextlib.contextmanager
def http_server(label, *, slow=False, fail=False):
    seen, entered, release = [], threading.Event(), threading.Event()
    secret = "test-" + uuid.uuid4().hex + "-${LITERAL}"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((msg, dict(self.headers)))
            assert self.headers["Authorization"] == secret
            method = msg["method"]
            if method == "initialize":
                result = {"protocolVersion": "2025-03-26", "capabilities": {}}
            elif "id" not in msg:
                self.send_response(202)
                self.end_headers()
                return
            elif method == "tools/list":
                result = {"tools": [{"name": "echo", "inputSchema": {"type": "object"}}]}
            else:
                entered.set()
                if slow:
                    release.wait(5)
                result = {"content": [{"type": "text", "text": label}]}
            answer = ({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32000, "message": secret}}
                      if fail and method == "tools/call" else {"jsonrpc": "2.0", "id": msg["id"], "result": result})
            self.send_response(200)
            self.send_header("Mcp-Session-Id", label)
            self.send_header("Content-Type", "text/event-stream" if method == "tools/call" else "application/json")
            self.end_headers()
            body = json.dumps(answer)
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write((f"data: {body}\n\n" if method == "tools/call" else body).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=.02), daemon=True)
    thread.start()
    spec = {"name": "host", "type": "http", "url": f"http://127.0.0.1:{server.server_port}/mcp",
            "headers": [{"name": "Authorization", "value": secret}]}
    try:
        yield spec, seen, entered, secret
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join()


def remote(directory, name="host", timeout=3):
    return mcp.open_client(name, acp_mcp.servers(session.load_settings(), directory)[name], timeout)


def test_two_sessions_same_name_http_auth_and_session_ids_are_isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LITERAL", "must-not-expand")
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    with http_server("one") as (spec1, seen1, _, secret1), http_server("two") as (spec2, seen2, _, secret2):
        b1 = acp_mcp.Broker(one, acp_mcp.validate([spec1], tmp_path))
        b2 = acp_mcp.Broker(two, acp_mcp.validate([spec2], tmp_path))
        try:
            with remote(one) as c1, remote(two) as c2:
                assert c1.tools()[0]["name"] == "echo"
                assert c2.tools()[0]["name"] == "echo"
                assert mcp.result_text(c1.call("echo", {})) == "one"
                assert mcp.result_text(c2.call("echo", {})) == "two"
                assert mcp.result_text(c1.call("echo", {})) == "one"
            for seen, label, directory in ((seen1, "one", one), (seen2, "two", two)):
                assert sum(msg["method"] == "initialize" for msg, _ in seen) == 1
                assert seen[-1][1]["Mcp-Session-Id"] == label
                assert seen[-1][1]["Mcp-Protocol-Version"] == "2025-03-26"
                for path in directory.rglob("*"):
                    if path.is_file():
                        text = path.read_text()
                        assert secret1 not in text and secret2 not in text
            assert not session.settings_path().exists()
        finally:
            b1.close()
            b2.close()
        assert not b1.root.exists() and not b2.root.exists()
        with remote(one) as stale, pytest.raises(mcp.McpError, match="reconnect"):
            stale.tools()


def test_rebinding_changes_endpoint_and_removed_name_never_falls_back(tmp_path):
    with http_server("old") as (old, _, _, _), http_server("new") as (new, _, _, _):
        b = acp_mcp.Broker(tmp_path, acp_mcp.validate([old], tmp_path))
        assert mcp.result_text(remote(tmp_path).call("echo", {})) == "old"
        b.close()
        b = acp_mcp.Broker(tmp_path, acp_mcp.validate([new], tmp_path))
        try:
            assert mcp.result_text(remote(tmp_path).call("echo", {})) == "new"
        finally:
            b.close()
        b = acp_mcp.Broker(tmp_path, {})
        try:
            session.save_setting("mcp_servers", {"host": {"url": new["url"]}})
            with pytest.raises(mcp.McpError, match="no longer"):
                remote(tmp_path).tools()
        finally:
            b.close()


def test_connection_errors_do_not_echo_host_secrets(tmp_path):
    with http_server("bad", fail=True) as (spec, _, _, secret):
        b = acp_mcp.Broker(tmp_path, acp_mcp.validate([spec], tmp_path))
        try:
            with pytest.raises(mcp.McpError) as error:
                remote(tmp_path).call("echo", {})
            assert secret not in str(error.value)
        finally:
            b.close()


def test_cancel_stops_a_blocked_http_request_before_returning(tmp_path):
    with http_server("slow", slow=True) as (spec, _, entered, _):
        b = acp_mcp.Broker(tmp_path, acp_mcp.validate([spec], tmp_path))
        errors = []

        def call_tool():
            try:
                remote(tmp_path).call("echo", {})
            except mcp.McpError as exc:
                errors.append(str(exc))

        worker = threading.Thread(target=call_tool)
        worker.start()
        try:
            assert entered.wait(3)
            proc = b.slots["host"].proc
            b.cancel()
            assert proc.poll() is not None
            worker.join(2)
            assert not worker.is_alive() and errors
        finally:
            b.close()


def test_worker_stays_in_the_parent_session_and_gets_its_own_process_group(tmp_path):
    with http_server("same-session") as (spec, _, _, _):
        b = acp_mcp.Broker(tmp_path, acp_mcp.validate([spec], tmp_path))
        try:
            assert remote(tmp_path).tools()[0]["name"] == "echo"
            proc = b.slots["host"].proc
            assert proc is not None
            assert os.getpgid(proc.pid) == proc.pid
            assert os.getsid(proc.pid) == os.getsid(0)
        finally:
            b.close()


def test_stdio_processes_are_reaped_and_owner_cannot_be_stolen(tmp_path):
    script = tmp_path / "server.py"
    script.write_text('''import json, os, sys
for line in sys.stdin:
    msg = json.loads(line)
    if "id" in msg:
        result = {"protocolVersion": "2025-03-26", "capabilities": {}} if msg["method"] == "initialize" else {
            "tools": [{"name": str(os.getpid()), "inputSchema": {"type": "object"}}]}
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
''')
    spec = {"name": "host", "command": sys.executable, "args": [str(script)], "env": []}
    b = acp_mcp.Broker(tmp_path, acp_mcp.validate([spec], tmp_path))
    try:
        child = int(remote(tmp_path).tools()[0]["name"])
        proc = b.slots["host"].proc
        with pytest.raises(ValueError, match="already connected"):
            acp_mcp.Broker(tmp_path, {})
    finally:
        b.close()
    assert proc.poll() is not None
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(.02)
    else:
        pytest.fail("MCP subprocess outlived its session")


@pytest.mark.parametrize("spec", [
    {"name": "bad name", "command": "x", "args": [], "env": []},
    {"name": "host", "type": "sse", "url": "http://localhost", "headers": []},
    {"name": "host", "type": "http", "url": "file:///etc/hosts", "headers": []},
    {"name": "host", "type": "http", "url": "http://user:pass@localhost", "headers": []},
    {"name": "host", "command": "x", "args": [7], "env": []},
    {"name": "host", "command": "x", "args": [], "env": [{"name": "x=y", "value": "z"}]},
])
def test_invalid_configs_are_rejected_without_echoing_values(tmp_path, spec):
    with pytest.raises(ValueError):
        acp_mcp.validate([spec], tmp_path)


def test_global_collisions_and_invalid_binding_fail_closed(tmp_path):
    session.save_setting("mcp_servers", {"host": {"command": "x"}})
    with pytest.raises(ValueError, match="shadow"):
        acp_mcp.validate([{"name": "host", "command": "x", "args": [], "env": []}], tmp_path)
    marker = tmp_path / acp_mcp.MARKER
    marker.parent.mkdir()
    marker.write_text("not JSON")
    with pytest.raises(mcp.McpError, match="unreadable"):
        acp_mcp.servers(session.load_settings(), tmp_path)


def test_missing_binding_fails_closed_and_can_be_reconnected(tmp_path):
    spec = {"name": "host", "command": sys.executable, "args": [], "env": []}
    b = acp_mcp.Broker(tmp_path, acp_mcp.validate([spec], tmp_path))
    b.close()
    (tmp_path / acp_mcp.MARKER).unlink()
    session.save_setting("mcp_servers", {"host": {"command": "must-not-run"}})
    with pytest.raises(mcp.McpError, match="reconnect"):
        acp_mcp.servers(session.load_settings(), tmp_path)
    b = acp_mcp.Broker(tmp_path, {})
    try:
        with pytest.raises(mcp.McpError, match="no longer"):
            remote(tmp_path).tools()
    finally:
        b.close()


def test_multiline_env_is_literal_but_header_injection_is_rejected(tmp_path):
    value = "line-one\n${LITERAL}\r\nline-three"
    spec = {"name": "host", "command": "x", "args": [], "env": [{"name": "MULTILINE", "value": value}]}
    assert acp_mcp.validate([spec], tmp_path)["host"]["env"]["MULTILINE"] == value
    for name, value in (("Authorization", "one\r\nX-Injected: two"), ("Bad Name", "value"), ("Bad:Name", "x")):
        spec = {"name": "host", "type": "http", "url": "http://localhost",
                "headers": [{"name": name, "value": value}]}
        with pytest.raises(ValueError):
            acp_mcp.validate([spec], tmp_path)


def test_failed_broker_setup_releases_lease_and_private_socket(tmp_path, monkeypatch):
    roots = []
    original_mkdtemp = acp_mcp.tempfile.mkdtemp
    original_write = session._atomic_write_json

    def record(*args, **kwargs):
        root = original_mkdtemp(*args, **kwargs)
        roots.append(acp_mcp.Path(root))
        return root

    def fail_marker(path, data):
        if str(path).endswith(acp_mcp.MARKER):
            raise OSError("disk write failed")
        original_write(path, data)

    monkeypatch.setattr(acp_mcp.tempfile, "mkdtemp", record)
    monkeypatch.setattr(session, "_atomic_write_json", fail_marker)
    with pytest.raises(OSError):
        acp_mcp.Broker(tmp_path, {})
    assert roots and all(not root.exists() for root in roots)
    monkeypatch.setattr(session, "_atomic_write_json", original_write)
    b = acp_mcp.Broker(tmp_path, {})
    b.close()
