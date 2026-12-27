"""A stopped turn is tidied while its session lock is held, so another Freehand on the session cannot be overwritten.

Two Agent objects on one session folder stand for two processes: the lock is a flock on the session's lock file, and
each takes it on a file descriptor of its own.
"""
from __future__ import annotations

import io
import json
import threading

import pytest
from rich.console import Console

from fakes import FakeResponses, call, say, transcript
from repl_driver import wait_until
from freehand import server, session, ui
from freehand.runtime import auth, osutil
from freehand.runtime.agent import Agent, SessionBusy


def journal(d):
    return [json.loads(line) for line in (d / "log" / "journal.jsonl").read_text().splitlines()]


def said_by_the_person(d):
    return [i["content"][0]["text"].rsplit("\n", 1)[-1] for i in transcript(d) if i.get("role") == "user"]


def free(d):
    """Whether another process could start a turn of this session now."""
    try:
        with Agent(d)._session_lock():
            return True
    except SessionBusy:
        return False


def saved(d):
    path = d / "transcript.json"
    return path.read_bytes() if path.exists() else None


def stop_at_the_first_command(kind, data):
    if kind == "tool_start":
        raise KeyboardInterrupt


def test_submit_tidies_a_stopped_turn_before_it_lets_the_lock_go(tmp_path):
    srv = FakeResponses([[call("bash", 1, command="echo one")]])
    try:
        session.save_setting("api_base", srv.url)
        d = session.create(tmp_path, interactive=True)
        agent = Agent(d)
        agent.start()
        agent.observer = stop_at_the_first_command
        tidy, was_free = agent.interrupted, []
        agent.interrupted = lambda: (was_free.append(free(d)), tidy())
        with pytest.raises(KeyboardInterrupt):
            agent.submit("run a command")
    finally:
        srv.close()
    assert was_free == [False]
    assert [e["kind"] for e in journal(d)].count("interrupt") == 1
    outputs = [i["output"] for i in transcript(d) if i.get("type") == "function_call_output"]
    assert outputs == ["[interrupted by the user before this finished]"]
    assert json.loads((d / ".state" / "meta.json").read_text())["status"] == "idle" and free(d)


def test_a_turn_stopped_in_the_browser_cannot_replace_one_started_in_another_window(tmp_path):
    srv = FakeResponses([[call("bash", 1, command="echo begun; sleep 30")], [say("the other window's answer")]])
    seen, taken = [], []
    try:
        session.save_setting("api_base", srv.url)
        session.set_trust(tmp_path, True)
        hub = server.Hub(tmp_path)
        c = hub.controller(session.create(tmp_path, interactive=True).name)
        c.listeners.append(seen.append)
        other = Agent(c.dir)
        other.start()
        tidy = c.agent.interrupted

        def another_window_sends_as_the_turn_stops():
            # the other window asks the moment it can: before the fix that was before this one had saved its stop
            try:
                taken.append(other.submit("from the other window"))
            except SessionBusy:
                taken.append(None)
            tidy()

        c.agent.interrupted = another_window_sends_as_the_turn_stops
        c.send("wait a while")
        wait_until(lambda: any(e["type"] == "tool_output" for e in seen), what="the command to start")
        c.interrupt()
        wait_until(lambda: any(e["type"] == "idle" for e in seen), what="the turn to stop")
        assert taken == [None]                     # the stopped turn was still this window's to tidy
        assert other.submit("from the other window") == ("replied", "the other window's answer")
    finally:
        srv.close()
    assert said_by_the_person(c.dir) == ["wait a while", "from the other window"]
    assert json.loads((c.dir / ".state" / "meta.json").read_text())["status"] == "idle"


def test_output_shared_between_turns_goes_after_what_another_window_did(tmp_path):
    srv = FakeResponses([[say("hi")]])
    try:
        session.save_setting("api_base", srv.url)
        d = session.create(tmp_path, interactive=True)
        here, there = Agent(d), Agent(d)
        here.start(), there.start()
        assert there.submit("hello from the other window") == ("replied", "hi")
        here.add_user_context("I ran this command myself:\n$ true")
    finally:
        srv.close()
    assert said_by_the_person(d) == ["hello from the other window", "$ true"]
    assert not [e for e in journal(d) if e["kind"] == "transcript_edit"]      # their turn is not an edit by hand


def test_output_is_not_shared_into_a_turn_another_window_is_running(tmp_path):
    session.set_trust(tmp_path, True)
    hub = server.Hub(tmp_path)
    c = hub.controller(session.create(tmp_path, interactive=True).name)
    output = io.StringIO()
    app = ui.Interactive(session.create(tmp_path, interactive=True), tmp_path,
                         console=Console(file=output, width=160, force_terminal=False))
    for d in (c.dir, app.dir):
        (d / ".state").mkdir(exist_ok=True)
    locks = [osutil.session_lock_path(d, auth.home()) for d in (c.dir, app.dir)]
    for path in locks:
        path.parent.mkdir(parents=True, exist_ok=True)
    with open(locks[0], "a+") as web, open(locks[1], "a+") as tty:
        osutil.lock(web, blocking=False)
        osutil.lock(tty, blocking=False)
        before = [saved(d) for d in (c.dir, app.dir)]
        event = c.shell("echo from-the-browser")
        app.shell("!echo from-the-terminal")
        assert [saved(d) for d in (c.dir, app.dir)] == before
    assert event["shared"] is False and "from-the-browser" in event["output"] and c.elsewhere
    shown = " ".join(output.getvalue().split())
    assert "from-the-terminal" in shown and "this output was not shared" in shown
    assert "The model will see this output" not in shown
    # once the other window is done, the same command is shared as before
    assert c.shell("echo from-the-browser")["shared"] is True
    assert said_by_the_person(c.dir) == ["[exit 0]"]


def test_a_message_run_without_the_interface_is_tidied_once_under_the_lock(tmp_path, monkeypatch):
    srv = FakeResponses([[say("first")], [call("bash", 1, command="echo one")]])
    try:
        session.save_setting("api_base", srv.url)
        d = session.create(tmp_path, interactive=True)
        console = Console(file=io.StringIO(), width=80, force_terminal=False)
        (d / "task.md").write_text("say first")
        assert ui.run_headless(d, console=console)[0] == 0
        finish, was_free = ui.Agent.finish, []

        def stop(self, kind, **data):
            if kind == "tool_start":
                raise KeyboardInterrupt

        monkeypatch.setattr(ui.Agent, "observe", stop)
        monkeypatch.setattr(ui.Agent, "finish", lambda self, *a: (was_free.append(free(d)), finish(self, *a)))
        assert ui.run_headless(d, console=console, message="run a command") == (130, "")
    finally:
        srv.close()
    assert was_free == [False]
    kinds = [e["kind"] for e in journal(d)]
    assert kinds.count("interrupt") == 1 and kinds[-1] == "finish"
    assert json.loads((d / ".state" / "meta.json").read_text())["status"] == "interrupted" and free(d)


def test_only_one_of_two_windows_gets_to_run_a_turn_at_a_time(tmp_path):
    srv = FakeResponses([[call("bash", 1, command="sleep 30")]])
    try:
        session.save_setting("api_base", srv.url)
        d = session.create(tmp_path, interactive=True)
        here, there = Agent(d), Agent(d)
        here.start(), there.start()
        began = threading.Event()
        here.observer = lambda kind, data: began.set() if kind == "tool_start" else None
        worker = threading.Thread(target=lambda: pytest.raises(Exception, here.submit, "wait"))
        worker.start()
        assert began.wait(20)
        with pytest.raises(SessionBusy):
            there.add_user_context("not while the other one works")
        here.cancel()
        worker.join(20)
    finally:
        srv.close()
    assert said_by_the_person(d) == ["wait"] and free(d)


def test_a_turn_stopped_before_it_began_keeps_what_another_window_did(tmp_path):
    srv = FakeResponses([[say("hi")]])
    try:
        session.save_setting("api_base", srv.url)
        d = session.create(tmp_path, interactive=True)
        here, there = Agent(d), Agent(d)
        here.start(), there.start()
        assert there.submit("hello from the other window") == ("replied", "hi")
        here.cancel()                                   # Esc, in the moment before the turn takes the lock
        with pytest.raises(Exception) as stopped:
            here.submit("never sent", clear_cancel=False)
        assert type(stopped.value).__name__ == "Cancelled"
    finally:
        srv.close()
    assert said_by_the_person(d) == ["hello from the other window"] and len(srv.requests) == 1
