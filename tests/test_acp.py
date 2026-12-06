"""Offline tests for the ACP adapter: a fake Responses API scripts the model; the JSON-RPC line protocol is real.

The editor side is stood in by two queues (Wire feeds stdin, Out collects stdout), so every test runs the same
`Connection.run` loop a real `freehand acp` process runs, including the worker thread a prompt turns into a turn.
"""
from __future__ import annotations

import base64
import json
import queue
import threading
import time
from pathlib import Path
from typing import Any

from freehand import acp, session as freesession
from fakes import PROMPT, TEST_PRICING, FakeResponses, call, meta, say, transcript

PNG = (b"\x89PNG\r\n\x1a\n" + b"0" * 40).hex()      # image_part checks magic bytes, not a real decode
PNG_B64 = base64.b64encode(bytes.fromhex(PNG)).decode("ascii")

BUSY = acp.BUSY


class Wire:
    """A stdin stand-in the test feeds at the moments it chooses, so a cancel can arrive mid-turn."""

    def __init__(self) -> None:
        self.lines: queue.Queue = queue.Queue()

    def send(self, message: dict[str, Any]) -> None:
        self.lines.put(json.dumps(message))

    def feed(self, raw: str) -> None:
        self.lines.put(raw)

    def close(self) -> None:
        self.lines.put(None)

    def __iter__(self) -> Any:
        return self

    def __next__(self) -> str:
        line = self.lines.get(timeout=30)
        if line is None:
            raise StopIteration
        return line


class Out:
    """A stdout stand-in handing each protocol line to the test as a parsed object, and keeping them all."""

    def __init__(self) -> None:
        self.q: queue.Queue = queue.Queue()
        self.history: list[dict[str, Any]] = []

    def write(self, line: str) -> int:
        message = json.loads(line)
        self.history.append(message)
        self.q.put(message)
        return len(line)

    def flush(self) -> None:
        pass


def wait_for(out: Out, pred: Any, timeout: float = 20.0) -> dict[str, Any]:
    """The first line that matches, whether it already went by (updates travel beside the answers) or is to come."""
    deadline = time.time() + timeout
    while True:
        for message in out.history:
            if pred(message):
                return message
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        try:
            out.q.get(timeout=remaining)
        except queue.Empty:
            break
    raise AssertionError("the agent never sent what the test waited for")


def session_dir(tmp_path: Path, url: str, workdir: Path, **config: Any) -> Path:
    """A session directory as session.create lays it out, but its config points at the fake server."""
    d = tmp_path / "sessions" / f"s{int(time.time() * 1000) % 1000000}-{threading.get_ident()}"
    d.mkdir(parents=True)
    (d / "prompt.md").write_text(PROMPT.read_text(encoding="utf-8"), encoding="utf-8")
    cfg: dict[str, Any] = {"api_base": url, "model": "fake", "workdir": str(workdir), "bash_timeout_s": 20,
                           "api_key_env": None, "pricing_per_token": TEST_PRICING}
    cfg.update(config)
    (d / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    return d


def connect(tmp_path: Path, monkeypatch: Any, script: list, **config: Any):
    """A Connection running its real loop against the fake server; returns the wire, the sink and the session."""
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "home"))
    srv = FakeResponses(script)
    d = session_dir(tmp_path, srv.url, tmp_path / "work", **config)
    inp, out = Wire(), Out()
    conn = acp.Connection(inp=inp, out=out, new_session=lambda cwd: d)
    thread = threading.Thread(target=conn.run, daemon=True)
    thread.start()
    inp.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}})
    wait_for(out, lambda m: m.get("id") == 1)
    inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(tmp_path / "work")}})
    answer = wait_for(out, lambda m: m.get("id") == 2)
    return inp, out, answer["result"]["sessionId"], d, srv, thread


def stop(inp: Wire, thread: threading.Thread) -> None:
    inp.close()
    thread.join(30)


def test_initialize_answers_the_one_version(tmp_path, monkeypatch):
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, [])
    try:
        assert sid == d.name
    finally:
        stop(inp, thread)
    srv.close()


def test_session_new_announces_the_project_commands(tmp_path, monkeypatch):
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, [])
    try:
        update = wait_for(out, lambda m: m.get("method") == "session/update"
                          and m["params"]["update"]["sessionUpdate"] == "available_commands_update")
        assert update["params"]["sessionId"] == sid
        assert update["params"]["update"]["availableCommands"] == []   # a bare workdir has no skills or commands
    finally:
        stop(inp, thread)
    srv.close()


def test_prompt_streams_the_reply_and_ends_the_turn(tmp_path, monkeypatch):
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, [[say("hello from the fake")]])
    try:
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "say hello"}]}})
        chunk = wait_for(out, lambda m: m.get("method") == "session/update"
                         and m["params"]["update"]["sessionUpdate"] == "agent_message_chunk")
        assert chunk["params"]["update"]["content"] == {"type": "text", "text": "hello from the fake"}
        done = wait_for(out, lambda m: m.get("id") == 3)
        assert done["result"] == {"stopReason": "end_turn"}
        assert meta(d)["status"] == "idle"
        sent = json.dumps(transcript(d))
        assert "say hello" in sent and "hello from the fake" in sent
    finally:
        stop(inp, thread)
    srv.close()


def test_a_tool_call_shows_as_execute_and_completes(tmp_path, monkeypatch):
    script = [[call("bash", 0, command="echo acp-tool-out")], [say("done")]]
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, script)
    try:
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "run echo"}]}})
        start = wait_for(out, lambda m: m.get("method") == "session/update"
                         and m["params"]["update"]["sessionUpdate"] == "tool_call")
        update = start["params"]["update"]
        assert (update["toolCallId"], update["name"], update["title"]) == ("call_1", "bash", "echo acp-tool-out")
        assert (update["kind"], update["status"]) == ("execute", "in_progress")
        assert update["rawInput"] == {"command": "echo acp-tool-out"}
        end = wait_for(out, lambda m: m.get("method") == "session/update"
                       and m["params"]["update"].get("sessionUpdate") == "tool_call_update")
        update = end["params"]["update"]
        assert update["toolCallId"] == "call_1" and update["status"] == "completed"
        assert update["rawOutput"]["output"].startswith("acp-tool-out")
        assert wait_for(out, lambda m: m.get("id") == 3)["result"] == {"stopReason": "end_turn"}
    finally:
        stop(inp, thread)
    srv.close()


def test_a_failing_command_shows_as_failed(tmp_path, monkeypatch):
    script = [[call("bash", 0, command="exit 3")], [say("seen it")]]
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, script)
    try:
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "run it"}]}})
        end = wait_for(out, lambda m: m.get("method") == "session/update"
                       and m["params"]["update"].get("sessionUpdate") == "tool_call_update")
        assert end["params"]["update"]["status"] == "failed"
        assert wait_for(out, lambda m: m.get("id") == 3)["result"] == {"stopReason": "end_turn"}
    finally:
        stop(inp, thread)
    srv.close()


def test_cancel_stops_a_running_turn(tmp_path, monkeypatch):
    gate = threading.Event()
    srv = FakeResponses([lambda body: [say("late")] if gate.wait(15) else [say("never")]])
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "home"))
    d = session_dir(tmp_path, srv.url, tmp_path / "work")
    inp, out = Wire(), Out()
    conn = acp.Connection(inp=inp, out=out, new_session=lambda cwd: d)
    thread = threading.Thread(target=conn.run, daemon=True)
    thread.start()
    try:
        inp.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}})
        wait_for(out, lambda m: m.get("id") == 1)
        inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(tmp_path / "work")}})
        sid = wait_for(out, lambda m: m.get("id") == 2)["result"]["sessionId"]
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "take your time"}]}})
        deadline = time.time() + 20
        while not srv.requests and time.time() < deadline:   # the turn is in flight only once the call is away
            time.sleep(0.02)
        assert srv.requests, "the fake server never saw the model call"
        inp.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": sid}})
        done = wait_for(out, lambda m: m.get("id") == 3)
        assert done["result"] == {"stopReason": "cancelled"}
        assert meta(d)["status"] == "idle"                   # interrupted() left a transcript that can continue
    finally:
        gate.set()                                           # free the fake server's handler before it closes
        stop(inp, thread)
        srv.close()


def test_a_second_prompt_while_running_is_busy(tmp_path, monkeypatch):
    gate = threading.Event()
    srv = FakeResponses([lambda body: [say("late")] if gate.wait(15) else [say("never")]])
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "home"))
    d = session_dir(tmp_path, srv.url, tmp_path / "work")
    inp, out = Wire(), Out()
    conn = acp.Connection(inp=inp, out=out, new_session=lambda cwd: d)
    thread = threading.Thread(target=conn.run, daemon=True)
    thread.start()
    try:
        inp.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}})
        wait_for(out, lambda m: m.get("id") == 1)
        inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(tmp_path / "work")}})
        sid = wait_for(out, lambda m: m.get("id") == 2)["result"]["sessionId"]
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "first"}]}})
        deadline = time.time() + 20
        while not srv.requests and time.time() < deadline:
            time.sleep(0.02)
        inp.send({"jsonrpc": "2.0", "id": 4, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "second"}]}})
        assert wait_for(out, lambda m: m.get("id") == 4)["error"]["code"] == BUSY
        inp.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": sid}})
        assert wait_for(out, lambda m: m.get("id") == 3)["result"] == {"stopReason": "cancelled"}
    finally:
        gate.set()
        stop(inp, thread)
        srv.close()


def test_prompt_to_an_unknown_session_is_an_error(tmp_path, monkeypatch):
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, [])
    try:
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": "nope", "prompt": [{"type": "text", "text": "hi"}]}})
        assert wait_for(out, lambda m: m.get("id") == 3)["error"]["code"] == -32602
    finally:
        stop(inp, thread)
    srv.close()


def test_unknown_methods_and_broken_lines_are_errors(tmp_path, monkeypatch):
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, [])
    try:
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/set_mode", "params": {"sessionId": sid}})
        assert wait_for(out, lambda m: m.get("id") == 3)["error"]["code"] == -32601
        inp.feed("this is not json\n")
        assert wait_for(out, lambda m: m.get("error") and m["error"]["code"] == -32700)
        inp.feed("[1, 2, 3]\n")
        assert wait_for(out, lambda m: m.get("error") and m["error"]["code"] == -32600)
    finally:
        stop(inp, thread)
    srv.close()


def test_an_empty_prompt_is_rejected(tmp_path, monkeypatch):
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, [])
    try:
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": []}})
        assert wait_for(out, lambda m: m.get("id") == 3)["error"]["code"] == -32602
    finally:
        stop(inp, thread)
    srv.close()


def test_an_image_block_reaches_the_transcript_as_an_image(tmp_path, monkeypatch):
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, [[say("got it")]])
    try:
        blocks = [{"type": "text", "text": "what is this"},
                  {"type": "image", "mimeType": "image/png", "data": PNG_B64},
                  {"type": "image", "mimeType": "image/png", "data": "!!not-base64!!"}]
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": blocks}})
        assert wait_for(out, lambda m: m.get("id") == 3)["result"] == {"stopReason": "end_turn"}
        sent = json.dumps(transcript(d))
        assert "data:image/png;base64," in sent          # the readable image sits in the message as an image part
        assert "could not be read" in sent               # the unreadable one becomes a note, not a crash
    finally:
        stop(inp, thread)
    srv.close()


def test_shutdown_cancels_a_turn_still_running(tmp_path, monkeypatch):
    gate = threading.Event()
    srv = FakeResponses([lambda body: [say("late")] if gate.wait(15) else [say("never")]])
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "home"))
    d = session_dir(tmp_path, srv.url, tmp_path / "work")
    inp, out = Wire(), Out()
    conn = acp.Connection(inp=inp, out=out, new_session=lambda cwd: d)
    thread = threading.Thread(target=conn.run, daemon=True)
    thread.start()
    inp.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}})
    wait_for(out, lambda m: m.get("id") == 1)
    inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(tmp_path / "work")}})
    sid = wait_for(out, lambda m: m.get("id") == 2)["result"]["sessionId"]
    inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
              "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "take your time"}]}})
    deadline = time.time() + 20
    while not srv.requests and time.time() < deadline:
        time.sleep(0.02)
    gate.set()
    inp.close()
    thread.join(30)
    assert not thread.is_alive()                          # shutdown joined the turn before the process exits
    srv.close()


def connect_resume(tmp_path: Path, monkeypatch: Any, script: list):
    """A connection over a real session directory under FREEHAND_HOME, the way session/load and session/list see
    sessions (session_dir's stand-in lives outside the sessions folder on purpose)."""
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "home"))
    srv = FakeResponses(script)
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    d = freesession.create(work, interactive=True,
                           overrides={"api_base": srv.url, "model": "fake", "api_key_env": None})
    inp, out = Wire(), Out()
    conn = acp.Connection(inp=inp, out=out, new_session=lambda cwd: d)
    thread = threading.Thread(target=conn.run, daemon=True)
    thread.start()
    inp.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}})
    wait_for(out, lambda m: m.get("id") == 1)
    return inp, out, d, srv, thread


def no_new_session(cwd):
    raise AssertionError("a resumed connection must not start a new session")


def test_initialize_and_session_new_declare_what_an_editor_can_do(tmp_path, monkeypatch):
    monkeypatch.setattr("freehand.ui.offered_models", lambda cfg: ["fake", "other"])
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, [])
    try:
        init = next(m for m in out.history if m.get("id") == 1)
        assert init["result"]["agentCapabilities"] == {"loadSession": True}
        option = next(m for m in out.history if m.get("id") == 2)["result"]["configOptions"][0]
        assert option["id"] == "model" and option["category"] == "model" and option["currentValue"] == "fake"
        assert [o["value"] for o in option["options"]] == ["fake", "other"]
    finally:
        stop(inp, thread)
    srv.close()


def test_the_editor_picks_another_model(tmp_path, monkeypatch):
    monkeypatch.setattr("freehand.ui.offered_models", lambda cfg: ["fake", "other"])
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, [[say("done")]])
    try:
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/set_config_option",
                  "params": {"sessionId": sid, "configId": "model", "value": "other"}})
        answer = wait_for(out, lambda m: m.get("id") == 3)
        assert answer["result"]["configOptions"][0]["currentValue"] == "other"
        assert json.loads((d / "config.json").read_text(encoding="utf-8"))["model"] == "other"
        inp.send({"jsonrpc": "2.0", "id": 4, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "go on"}]}})
        assert wait_for(out, lambda m: m.get("id") == 4)["result"] == {"stopReason": "end_turn"}
    finally:
        stop(inp, thread)
    srv.close()


def test_unknown_options_and_sessions_are_rejected(tmp_path, monkeypatch):
    inp, out, sid, d, srv, thread = connect(tmp_path, monkeypatch, [])
    try:
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/set_config_option",
                  "params": {"sessionId": sid, "configId": "thinking", "value": "high"}})
        assert wait_for(out, lambda m: m.get("id") == 3)["error"]["code"] == -32602
        inp.send({"jsonrpc": "2.0", "id": 4, "method": "session/set_config_option",
                  "params": {"sessionId": "nope", "configId": "model", "value": "other"}})
        assert wait_for(out, lambda m: m.get("id") == 4)["error"]["code"] == -32602
    finally:
        stop(inp, thread)
    srv.close()


def test_a_model_cannot_be_picked_mid_turn(tmp_path, monkeypatch):
    gate = threading.Event()
    srv = FakeResponses([lambda body: [say("late")] if gate.wait(15) else [say("never")]])
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "home"))
    d = session_dir(tmp_path, srv.url, tmp_path / "work")
    inp, out = Wire(), Out()
    conn = acp.Connection(inp=inp, out=out, new_session=lambda cwd: d)
    thread = threading.Thread(target=conn.run, daemon=True)
    thread.start()
    try:
        inp.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}})
        wait_for(out, lambda m: m.get("id") == 1)
        inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(tmp_path / "work")}})
        sid = wait_for(out, lambda m: m.get("id") == 2)["result"]["sessionId"]
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "first"}]}})
        deadline = time.time() + 20
        while not srv.requests and time.time() < deadline:
            time.sleep(0.02)
        inp.send({"jsonrpc": "2.0", "id": 4, "method": "session/set_config_option",
                  "params": {"sessionId": sid, "configId": "model", "value": "other"}})
        assert wait_for(out, lambda m: m.get("id") == 4)["error"]["code"] == BUSY
        inp.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": sid}})
        assert wait_for(out, lambda m: m.get("id") == 3)["result"] == {"stopReason": "cancelled"}
    finally:
        gate.set()
        stop(inp, thread)
        srv.close()


def test_a_loaded_session_replays_its_history(tmp_path, monkeypatch):
    inp, out, d, srv, thread = connect_resume(tmp_path, monkeypatch, [[say("first reply")], [say("second reply")]])
    try:
        inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(tmp_path / "work")}})
        sid = wait_for(out, lambda m: m.get("id") == 2)["result"]["sessionId"]
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "first"}]}})
        assert wait_for(out, lambda m: m.get("id") == 3)["result"] == {"stopReason": "end_turn"}
    finally:
        stop(inp, thread)

    inp2, out2 = Wire(), Out()                   # a fresh agent process, as an editor restart is
    conn = acp.Connection(inp=inp2, out=out2, new_session=no_new_session)
    thread = threading.Thread(target=conn.run, daemon=True)
    thread.start()
    try:
        inp2.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}})
        wait_for(out2, lambda m: m.get("id") == 1)
        inp2.send({"jsonrpc": "2.0", "id": 2, "method": "session/load",
                   "params": {"sessionId": d.name, "cwd": str(tmp_path / "work")}})
        user = wait_for(out2, lambda m: m.get("method") == "session/update"
                        and m["params"]["sessionId"] == d.name
                        and m["params"]["update"]["sessionUpdate"] == "user_message_chunk")
        assert user["params"]["update"]["content"]["text"] == "first"
        reply = wait_for(out2, lambda m: m.get("method") == "session/update"
                         and m["params"]["sessionId"] == d.name
                         and m["params"]["update"]["sessionUpdate"] == "agent_message_chunk")
        assert reply["params"]["update"]["content"]["text"] == "first reply"
        assert wait_for(out2, lambda m: m.get("id") == 2)["result"]["sessionId"] == d.name
        inp2.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                   "params": {"sessionId": d.name, "prompt": [{"type": "text", "text": "second"}]}})
        assert wait_for(out2, lambda m: m.get("id") == 3)["result"] == {"stopReason": "end_turn"}
        assert "second reply" in json.dumps(transcript(d))
    finally:
        stop(inp2, thread)
        srv.close()


def test_a_load_of_an_unknown_session_says_so(tmp_path, monkeypatch):
    inp, out, d, srv, thread = connect_resume(tmp_path, monkeypatch, [])
    try:
        inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/load",
                  "params": {"sessionId": "20260101-000000-abcdef", "cwd": str(tmp_path / "work")}})
        answer = wait_for(out, lambda m: m.get("id") == 2)
        assert answer["error"]["code"] == acp.NOT_FOUND
        assert answer["error"]["data"] == {"sessionId": "20260101-000000-abcdef"}
    finally:
        stop(inp, thread)
    srv.close()


def test_a_loaded_session_replays_a_tool_call(tmp_path, monkeypatch):
    inp, out, d, srv, thread = connect_resume(tmp_path, monkeypatch, [[call("bash", 0, command="echo hi")],
                                                                      [say("done")]])
    try:
        inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(tmp_path / "work")}})
        sid = wait_for(out, lambda m: m.get("id") == 2)["result"]["sessionId"]
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "run echo hi"}]}})
        assert wait_for(out, lambda m: m.get("id") == 3)["result"] == {"stopReason": "end_turn"}
    finally:
        stop(inp, thread)

    inp2, out2 = Wire(), Out()
    conn = acp.Connection(inp=inp2, out=out2, new_session=no_new_session)
    thread = threading.Thread(target=conn.run, daemon=True)
    thread.start()
    try:
        inp2.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}})
        wait_for(out2, lambda m: m.get("id") == 1)
        inp2.send({"jsonrpc": "2.0", "id": 2, "method": "session/load",
                   "params": {"sessionId": d.name, "cwd": str(tmp_path / "work")}})
        start = wait_for(out2, lambda m: m.get("method") == "session/update"
                         and m["params"]["update"]["sessionUpdate"] == "tool_call")
        update = start["params"]["update"]
        assert update["kind"] == "execute" and update["name"] == "bash" and update["status"] == "in_progress"
        assert update["title"] == "echo hi"
        end = wait_for(out2, lambda m: m.get("method") == "session/update"
                       and m["params"]["update"]["sessionUpdate"] == "tool_call_update")
        assert end["params"]["update"]["status"] == "completed"
        assert "hi" in end["params"]["update"]["content"][0]["content"]["text"]
    finally:
        stop(inp2, thread)
        srv.close()


def test_session_list_offers_previous_sessions_newest_first(tmp_path, monkeypatch):
    monkeypatch.setattr(acp, "LIST_PAGE", 1)
    inp, out, d_a, srv, thread = connect_resume(tmp_path, monkeypatch, [[say("a reply")]])
    try:
        inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(tmp_path / "work")}})
        sid_a = wait_for(out, lambda m: m.get("id") == 2)["result"]["sessionId"]
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid_a, "prompt": [{"type": "text", "text": "alpha"}]}})
        wait_for(out, lambda m: m.get("id") == 3)
    finally:
        stop(inp, thread)
    srv.close()
    inp, out, d_b, srv, thread = connect_resume(tmp_path, monkeypatch, [[say("b reply")]])
    try:
        inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(tmp_path / "work")}})
        sid_b = wait_for(out, lambda m: m.get("id") == 2)["result"]["sessionId"]
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                  "params": {"sessionId": sid_b, "prompt": [{"type": "text", "text": "beta"}]}})
        wait_for(out, lambda m: m.get("id") == 3)
    finally:
        stop(inp, thread)
    srv.close()

    inp, out = Wire(), Out()                     # a fresh agent process lists what it did not create
    conn = acp.Connection(inp=inp, out=out, new_session=no_new_session)
    thread = threading.Thread(target=conn.run, daemon=True)
    thread.start()
    try:
        inp.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}})
        wait_for(out, lambda m: m.get("id") == 1)
        inp.send({"jsonrpc": "2.0", "id": 2, "method": "session/list", "params": {}})
        page = wait_for(out, lambda m: m.get("id") == 2)["result"]
        assert [s["sessionId"] for s in page["sessions"]] == [d_b.name]
        assert page["sessions"][0]["title"] == "beta" and page["sessions"][0]["cwd"] == str(tmp_path / "work")
        assert "updatedAt" in page["sessions"][0] and page["nextCursor"] == "1"
        inp.send({"jsonrpc": "2.0", "id": 3, "method": "session/list", "params": {"cursor": page["nextCursor"]}})
        page = wait_for(out, lambda m: m.get("id") == 3)["result"]
        assert [s["sessionId"] for s in page["sessions"]] == [d_a.name]
        assert "nextCursor" not in page
    finally:
        stop(inp, thread)
