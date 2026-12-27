"""The HTTP transport never follows a redirect: the credentials are for the configured address only."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from freehand import mcp


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_a_redirect_is_reported_and_its_target_never_receives_the_credentials(status):
    seen: list[dict] = []

    class Target(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _answer(self):
            seen.append({"method": self.command, "headers": dict(self.headers)})
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-06-18"}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = _answer

    target = serve(Target)

    class Origin(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(status)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()

    origin = serve(Origin)
    try:
        client = mcp.Client("redirect", {"url": f"http://127.0.0.1:{origin.server_port}/mcp",
                                         "headers": {"Authorization": "Bearer secret", "X-Api-Key": "key"}},
                            timeout=2)
        with pytest.raises(mcp.McpError, match=rf"redirected \(HTTP {status}\) to http://127\.0\.0\.1:\d+/elsewhere;"):
            client.request("initialize")
    finally:
        for server in (origin, target):
            server.shutdown()
            server.server_close()
    assert seen == []


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_a_relative_location_is_reported_as_given_and_not_offered_as_a_url(status):
    class Origin(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(status)
            self.send_header("Location", "/service/")
            self.send_header("Content-Length", "0")
            self.end_headers()

    origin = serve(Origin)
    try:
        client = mcp.Client("relative", {"url": f"http://127.0.0.1:{origin.server_port}/mcp"}, timeout=2)
        with pytest.raises(mcp.McpError) as caught:
            client.request("initialize")
    finally:
        origin.shutdown()
        origin.server_close()
    message = str(caught.value)
    assert f"redirected (HTTP {status}) to /service/;" in message
    assert "Check the complete endpoint with the service provider" in message
    assert "Set the server's url to that address" not in message
