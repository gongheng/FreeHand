"""An HTTP CONNECT target brackets IPv6 literals before appending the port."""
from __future__ import annotations

import io

import pytest

from freehand.runtime import wsclient


@pytest.mark.parametrize("host, authority", [("2001:db8::1", "[2001:db8::1]:443"),
                                            ("api.example.test", "api.example.test:443")])
def test_proxy_connect_uses_an_unambiguous_authority(monkeypatch, host, authority):
    class ProxySocket:
        def __init__(self):
            self.response = io.BytesIO(b"HTTP/1.1 200 Connection established\r\n\r\n")
            self.sent = b""

        def sendall(self, data):
            self.sent += data

        def recv(self, n):
            return self.response.read(n)

    sock = ProxySocket()
    monkeypatch.setattr(wsclient, "_proxy_for", lambda *args: "http://proxy.example.test:8080")
    monkeypatch.setattr(wsclient, "connect_tcp", lambda *args, **kwargs: sock)
    assert wsclient._connect(host, 443, "wss", 1) is sock
    assert sock.sent.decode().splitlines()[:2] == [f"CONNECT {authority} HTTP/1.1", f"Host: {authority}"]
