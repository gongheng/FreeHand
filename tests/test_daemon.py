"""The desktop app's background server: reused while it runs, replaced when idle and out of date, ended when idle."""
from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
from unittest.mock import Mock

import pytest

from freehand import daemon


def stop(state):
    try:
        os.kill(state["pid"], 15)
    except (ProcessLookupError, TypeError, KeyError):
        pass


@pytest.mark.parametrize("truncated_shutdown", [False, True])
def test_a_background_server_is_started_reused_and_replaced_by_a_newer_build(
    tmp_path, monkeypatch, truncated_shutdown
):
    original_call = daemon._call

    def call(state, path, *args, **kwargs):
        result = original_call(state, path, *args, **kwargs)
        if path == "/api/shutdown" and truncated_shutdown:
            raise http.client.IncompleteRead(b"", 12)
        return result

    monkeypatch.setattr(daemon, "_call", call)
    monkeypatch.setenv("FREEHAND_WEB_BUILD", "build-a")
    first = daemon.ensure(tmp_path)
    state = daemon.read_state()
    try:
        assert first["reused"] is False and state["build"] == "build-a"
        if os.name != "nt":            # there it is private through the user profile's access list, not a mode
            if os.name != "nt":  # no mode bits on Windows: the profile directory keeps it private
                assert oct(daemon.state_path().stat().st_mode)[-3:] == "600"       # it holds the token
        assert daemon.ensure(tmp_path) == {**first, "reused": True}             # the app opened again: same server
        assert daemon.ping(state)["busy"] is False
        monkeypatch.setenv("FREEHAND_WEB_BUILD", "build-b")                     # an update, while it is idle
        second = daemon.ensure(tmp_path)
        assert second["reused"] is False and second["url"] != first["url"]
        assert daemon.ping(state) is None and daemon.read_state()["build"] == "build-b"
    finally:
        stop(daemon.read_state() or {})


def test_an_out_of_date_server_that_is_working_is_kept(monkeypatch):
    state = {"url": "http://127.0.0.1:1/?token=t", "token": "t"}
    monkeypatch.setattr(daemon, "read_state", lambda: state)
    monkeypatch.setattr(daemon, "ping", lambda s: {"build": "old", "busy": True, "version": "0.1"})
    monkeypatch.setattr(daemon, "_call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked to stop")))
    assert daemon.ensure(__import__("pathlib").Path(".")) == {"url": state["url"], "version": "0.1", "reused": True,
                                                              "stale": True}


def test_an_idle_background_server_ends_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEHAND_WEB_IDLE_S", "1")
    daemon.ensure(tmp_path)
    state = daemon.read_state()
    end = time.time() + 10
    # Opening the file repeatedly while waiting for its removal can itself prevent a Windows rename.
    while time.time() < end and daemon.state_path().exists():
        time.sleep(0.2)
    assert daemon.read_state() is None and daemon.ping(state) is None
    assert json.loads(json.dumps(state))["pid"]


def test_ping_treats_an_incomplete_response_as_unavailable(monkeypatch):
    def incomplete(*args, **kwargs):
        raise http.client.IncompleteRead(b"", 12)

    monkeypatch.setattr(daemon, "_call", incomplete)
    assert daemon.ping({}) is None


@pytest.mark.parametrize("status", [409, 403, 500])
def test_a_refused_shutdown_never_starts_a_second_server(tmp_path, monkeypatch, status):
    state = {"url": "http://127.0.0.1:1/?token=t", "token": "t"}
    monkeypatch.setattr(daemon, "read_state", lambda: state)
    monkeypatch.setattr(daemon, "ping", lambda s: {"build": "old", "busy": False, "version": "0.1"})

    def refuse(state, path, body):
        assert path == "/api/shutdown"
        raise urllib.error.HTTPError(state["url"], status, "Refused", {}, None)

    def no_start(*args, **kwargs):
        pytest.fail("must not start a second server when the old one refused to stop")

    monkeypatch.setattr(daemon, "_call", refuse)
    monkeypatch.setattr(daemon.subprocess, "Popen", no_start)
    if status == 409:
        assert daemon.ensure(tmp_path) == {"url": state["url"], "version": "0.1", "reused": True, "stale": True}
    else:
        with pytest.raises(urllib.error.HTTPError) as error:
            daemon.ensure(tmp_path)
        assert error.value.code == status


def test_windows_state_is_unpublished_before_its_delete_pending_window(tmp_path, monkeypatch):
    from pathlib import Path

    path = tmp_path / 'web.json'
    retired = tmp_path / 'retired.json'
    path.write_text('{}')
    monkeypatch.setattr(daemon.osutil, 'WINDOWS', True)
    monkeypatch.setattr(daemon, 'read_state', lambda: {'pid': os.getpid()})
    unlink = Path.unlink
    observed = []

    def observe(target, **kwargs):
        observed.append(path.exists())
        return unlink(target, **kwargs)

    monkeypatch.setattr(Path, 'unlink', observe)
    daemon._remove_own_state(path, retired)
    assert observed == [False] and not retired.exists()


def test_busy_windows_state_is_rechecked_before_removal(tmp_path, monkeypatch):
    from pathlib import Path

    path = tmp_path / 'web.json'
    retired = tmp_path / 'retired.json'
    path.write_text('{}')
    monkeypatch.setattr(daemon.osutil, 'WINDOWS', True)
    owner = os.getpid()
    monkeypatch.setattr(daemon, 'read_state', lambda: {'pid': owner})
    replace = Path.replace

    def busy(target, destination):
        nonlocal owner
        if owner == os.getpid():
            owner += 1
            raise PermissionError('file in use')
        return replace(target, destination)

    monkeypatch.setattr(Path, 'replace', busy)
    daemon._remove_own_state(path, retired)
    assert path.exists() and not retired.exists()


def test_windows_startup_waits_for_readable_state_without_launching_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(daemon.osutil, 'WINDOWS', True)
    monkeypatch.setenv('FREEHAND_WEB_BUILD', 'new')
    state = {'url': 'http://127.0.0.1/', 'build': 'new'}
    read = Mock(side_effect=[None, PermissionError(13, 'in use'), state])
    launch = Mock()
    monkeypatch.setattr(daemon, 'read_state', read)
    monkeypatch.setattr(daemon.osutil, 'popen_detached', launch)
    monkeypatch.setattr(daemon, 'ping', lambda state: {'build': 'new'})
    assert daemon.ensure(tmp_path)['url'] == state['url']
    launch.assert_called_once()


def test_access_denied_on_initial_state_check_never_launches_a_second_server(tmp_path, monkeypatch):
    monkeypatch.setattr(daemon.osutil, 'WINDOWS', True)
    monkeypatch.setattr(daemon, 'read_state', Mock(side_effect=PermissionError(13, 'in use')))
    launch = Mock()
    monkeypatch.setattr(daemon.osutil, 'popen_detached', launch)
    with pytest.raises(PermissionError):
        daemon.ensure(tmp_path)
    launch.assert_not_called()


@pytest.mark.parametrize('windows', [False, True])
def test_persistent_startup_denial_is_reported_not_treated_as_missing(tmp_path, monkeypatch, windows):
    monkeypatch.setattr(daemon.osutil, 'WINDOWS', windows)
    monkeypatch.setenv('FREEHAND_WEB_BUILD', 'new')
    monkeypatch.setattr(daemon, 'START_TIMEOUT_S', 0.25)
    clock = Mock()
    clock.monotonic.side_effect = [0, 0, 0, 0.2, 0.2]
    monkeypatch.setattr(daemon, 'time', clock)
    read = Mock(side_effect=[None, PermissionError(13, 'in use'), PermissionError(13, 'in use')])
    monkeypatch.setattr(daemon, 'read_state', read)
    launch = Mock()
    monkeypatch.setattr(daemon.osutil, 'popen_detached', launch)
    with pytest.raises(PermissionError):
        daemon.ensure(tmp_path)
    assert read.call_count == (3 if windows else 2)
    launch.assert_called_once()
