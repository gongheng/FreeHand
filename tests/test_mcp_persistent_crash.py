"""Persistent stdio MCP daemons exit when their child dies so the next call starts a fresh server."""
from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import threading
import time

import pytest

from freehand import cli, mcp, session
from repl_driver import wait_until

CRASHABLE_SERVER = r'''
import json, os, sys, time
from pathlib import Path

time.sleep(float(os.environ.get("START_DELAY", 0)))
count = 0
for line in sys.stdin:
    m = json.loads(line)
    method = m.get("method")
    if method == "initialize":
        res = {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {"tools": {}}}
    elif method == "tools/list":
        res = {"tools": [
            {"name": "ping_pid", "description": "Return pid and call count."},
            {"name": "crash", "description": "Exit abruptly."},
            {"name": "slow", "description": "Answer after four seconds."},
        ]}
    elif method == "tools/call":
        name = m["params"]["name"]
        if name == "crash":
            os._exit(1)
        if name == "slow":
            Path(__file__).with_suffix(".busy").touch()
            time.sleep(4)
        if name in ("ping_pid", "slow"):
            count += 1
            res = {"content": [{"type": "text", "text": f"pid={os.getpid()} n={count}"}]}
        else:
            sys.stdout.write(json.dumps({
                "jsonrpc": "2.0", "id": m["id"],
                "error": {"code": -32602, "message": f"Unknown tool: {name}"},
            }) + "\n")
            sys.stdout.flush()
            continue
    else:
        continue
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": res}) + "\n")
    sys.stdout.flush()
'''


def _parse_pid_count(text: str) -> tuple[int, int]:
    parts = dict(item.split("=", 1) for item in text.strip().split())
    return int(parts["pid"]), int(parts["n"])


def _stop_daemon(sock) -> None:
    if sock.exists():
        try:
            mcp._sock_call(sock, {"op": "stop"}, timeout=2.0)
        except Exception:
            pass


def _wait_process_gone(pid: int, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.02)


@pytest.fixture()
def crashable_server(tmp_path, capsys):
    if not hasattr(socket, "AF_UNIX"):
        pytest.skip("Unix sockets required")
    script = tmp_path / "crashable_mcp.py"
    script.write_text(CRASHABLE_SERVER)
    assert cli.main(["mcp", "add", "crashy", "--persistent", "--", sys.executable, str(script)]) == 0
    capsys.readouterr()
    spec = session.load_settings()["mcp_servers"]["crashy"]
    sock = mcp._socket_path("crashy", spec)
    try:
        yield spec, sock
    finally:
        _stop_daemon(sock)


def test_persistent_server_restarts_after_crashing_during_a_call(crashable_server, capsys):
    _, sock = crashable_server
    assert cli.main(["mcp", "call", "crashy", "ping_pid", "--timeout", "10"]) == 0
    pid1, n1 = _parse_pid_count(capsys.readouterr().out)
    assert n1 == 1

    assert cli.main(["mcp", "call", "crashy", "ping_pid", "--timeout", "10"]) == 0
    pid1_again, n2 = _parse_pid_count(capsys.readouterr().out)
    assert (pid1_again, n2) == (pid1, 2)

    assert cli.main(["mcp", "call", "crashy", "crash", "--timeout", "10"]) == 1
    assert "the server stopped" in capsys.readouterr().err

    assert cli.main(["mcp", "call", "crashy", "ping_pid", "--timeout", "10"]) == 0
    pid2, n_after = _parse_pid_count(capsys.readouterr().out)
    assert pid2 != pid1 and n_after == 1

    assert cli.main(["mcp", "call", "crashy", "ping_pid", "--timeout", "10"]) == 0
    pid2_again, n_after_2 = _parse_pid_count(capsys.readouterr().out)
    assert (pid2_again, n_after_2) == (pid2, 2)
    assert sock.exists()


def test_persistent_server_restarts_after_child_exits_while_idle(crashable_server, capsys):
    _, _ = crashable_server
    assert cli.main(["mcp", "call", "crashy", "ping_pid", "--timeout", "10"]) == 0
    pid1, n1 = _parse_pid_count(capsys.readouterr().out)
    assert n1 == 1

    os.kill(pid1, signal.SIGKILL)
    _wait_process_gone(pid1)

    assert cli.main(["mcp", "call", "crashy", "ping_pid", "--timeout", "10"]) == 0
    pid2, n2 = _parse_pid_count(capsys.readouterr().out)
    assert pid2 != pid1 and n2 == 1


def test_persistent_daemon_exits_promptly_when_child_dies_while_idle(crashable_server):
    spec, sock = crashable_server
    daemon = threading.Thread(target=mcp.serve_daemon, args=("crashy", spec, 60.0), daemon=True)
    daemon.start()
    deadline = time.time() + 10.0
    while time.time() < deadline:
        if sock.exists():
            try:
                mcp._sock_call(sock, {"op": "ping"}, timeout=2.0)
                break
            except Exception:
                pass
        time.sleep(0.05)

    res = mcp._sock_call(sock, {"op": "call", "tool": "ping_pid", "arguments": {}}, timeout=5.0)
    pid1, _ = _parse_pid_count(mcp.result_text(res["result"]))
    os.kill(pid1, signal.SIGKILL)
    daemon.join(5.0)
    assert not daemon.is_alive()
    assert not sock.exists()


def test_normal_tool_error_keeps_persistent_server_alive(crashable_server, capsys):
    assert cli.main(["mcp", "call", "crashy", "ping_pid", "--timeout", "10"]) == 0
    pid1, n1 = _parse_pid_count(capsys.readouterr().out)
    assert n1 == 1

    assert cli.main(["mcp", "call", "crashy", "no_such_tool", "--timeout", "10"]) == 1
    assert "Unknown tool: no_such_tool" in capsys.readouterr().err

    assert cli.main(["mcp", "call", "crashy", "ping_pid", "--timeout", "10"]) == 0
    pid2, n2 = _parse_pid_count(capsys.readouterr().out)
    assert (pid2, n2) == (pid1, 2)


def _start_call(tool: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "freehand", "mcp", "call", "crashy", tool, "--timeout", "30"],
                            stdout=subprocess.PIPE, text=True)


def test_a_call_waits_for_a_busy_persistent_server(crashable_server, capsys, tmp_path):
    assert cli.main(["mcp", "call", "crashy", "ping_pid", "--timeout", "10"]) == 0
    pid, _ = _parse_pid_count(capsys.readouterr().out)

    slow = _start_call("slow")
    wait_until((tmp_path / "crashable_mcp.busy").exists, timeout=10, what="server handling the slow call")
    assert cli.main(["mcp", "call", "crashy", "ping_pid", "--timeout", "10"]) == 0
    assert _parse_pid_count(capsys.readouterr().out) == (pid, 3)
    assert _parse_pid_count(slow.communicate(timeout=10)[0]) == (pid, 2)


def test_first_calls_at_the_same_time_start_one_persistent_server(crashable_server, tmp_path, monkeypatch):
    starts = tmp_path / "starts"
    script = tmp_path / "crashable_mcp.py"
    script.write_text(f"open({str(starts)!r}, 'a').write('x')\n" + script.read_text())
    monkeypatch.setenv("START_DELAY", "3")
    calls = [_start_call("ping_pid") for _ in range(3)]
    answers = [_parse_pid_count(p.communicate(timeout=30)[0]) for p in calls]
    assert len({pid for pid, _ in answers}) == 1
    assert sorted(n for _, n in answers) == [1, 2, 3]
    assert starts.read_text() == "x"


def test_unlink_socket_keeps_a_replacement_file_at_the_same_path(tmp_path):
    path = tmp_path / "server.sock"
    other = tmp_path / "replacement.sock"
    path.write_text("old")
    old_id = mcp._socket_id(path)
    other.write_text("new")
    other.replace(path)
    assert mcp._socket_id(path) != old_id
    mcp._unlink_socket(path, old_id)
    assert path.exists() and path.read_text() == "new"
    mcp._unlink_socket(path, mcp._socket_id(path))
    assert not path.exists()

