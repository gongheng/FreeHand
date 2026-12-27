"""CLI UX regression matrix: narrow/wide consoles, CJK/Emoji wide chars, width resize & rapid Esc/Ctrl-C interrupts."""
from __future__ import annotations

import time

import pytest

from fakes import FakeResponses, call, say
from freehand import session
from repl_driver import Driver, wait_until


@pytest.mark.parametrize("width", [50, 80, 140])
def test_cli_renders_cjk_markdown_and_survives_resize_across_terminal_widths(tmp_path, isolated_home, width):
    srv = FakeResponses([
        [say("你好，**世界** 🚀\n\n| 列一 | 列二 |\n|---|---|\n| 中文 | value |\n\n"
             "```python\ndef add(a, b):\n    return a + b\n```\n")],
    ])
    try:
        session.save_setting("api_base", srv.url)
        d = session.create(tmp_path, interactive=True)
        drv = Driver(d, tmp_path, width=width)
        drv.turn("请用中文回复")
        # Simulate live terminal width change between turns and run /status + /help
        drv.app.c.width = 110 if width < 100 else 55
        drv.send("/status\r")
        wait_until(lambda: "Model" in drv.out, timeout=10, what="/status after resize")
        drv.send("/help\r")
        wait_until(lambda: "Conversation" in drv.out, timeout=10, what="/help after resize")
        drv.quit()
    finally:
        srv.close()
    assert "你好" in drv.out and "return a + b" in drv.out and "Traceback" not in drv.out


def test_cli_rapid_interrupt_during_running_command_stays_clean(tmp_path, isolated_home):
    srv = FakeResponses([
        [call("bash", 1, command="sleep 30")],
        [say("Recovered cleanly.")],
    ])
    try:
        session.save_setting("api_base", srv.url)
        d = session.create(tmp_path, interactive=True)
        drv = Driver(d, tmp_path, width=90)
        drv.send("run sleep\r")
        wait_until(lambda: drv.app.agent._proc is not None, timeout=10, what="sleep process to start")
        # Rapid Esc + Ctrl-C while bash is running
        drv.send("\x1b")
        time.sleep(0.05)
        drv.send("\x03")
        drv.wait_idle()
        # Next turn must still work without transcript corruption
        drv.turn("are you still working?")
        drv.quit()
    finally:
        srv.close()
    assert "Recovered cleanly." in drv.out and "Traceback" not in drv.out


def test_windows_without_git_bash_says_what_to_install_instead_of_starting(monkeypatch, capsys, isolated_home):
    import sys
    from freehand import cli
    from freehand.runtime import osutil

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(osutil, "find_bash", lambda: None)
    rc = cli.main([])
    err = capsys.readouterr().err
    assert rc == 2 and "Git for Windows" in err and "FREEHAND_BASH" in err
    # what starts no session still works: doctor is how the person finds out what is missing
    assert cli.windows_problem("doctor") is None and cli.windows_problem("web") is None
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0


def test_windows_with_git_bash_is_not_turned_away_and_acp_says_why_it_cannot_run(monkeypatch, capsys, isolated_home):
    import sys
    from freehand import cli
    from freehand.runtime import osutil

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(osutil, "find_bash", lambda: r"C:\Program Files\Git\bin\bash.exe")
    assert cli.windows_problem(None) is None and cli.windows_problem("check") is None
    assert cli.main(["acp"]) == 2
    assert "Unix sockets" in capsys.readouterr().err


def test_trace_finds_headless_session_in_cwd_and_check_keeps_toplevel_flags(tmp_path, isolated_home, monkeypatch,
                                                                            capsys):
    from freehand import cli

    monkeypatch.chdir(tmp_path)
    srv = FakeResponses([[say("headless-done")]])
    try:
        session.save_setting("api_base", srv.url)
        session.set_trust(tmp_path, True)
        rc = cli.main(["-p", "say hi"])
        assert rc == 0
        capsys.readouterr()
        # `freehand trace --verify` with no ID must find the latest headless `-p` session in cwd.
        assert cli.main(["trace", "--verify"]) == 0
        out = capsys.readouterr().out
        assert "verified" in out.lower() or "ok" in out.lower() or "request" in out.lower()
    finally:
        srv.close()
    # Top-level `--provider` / `--api-base` before `check` must not be overwritten by subparser defaults.
    monkeypatch.setenv("CUSTOM_CHECK_KEY", "sk-test")
    srv2 = FakeResponses([[say("ok")]])
    try:
        rc2 = cli.main(["--provider", "openai-responses", "--api-base", srv2.url,
                        "--api-key-env", "CUSTOM_CHECK_KEY", "--model", "gpt-6-astra", "check"])
        out2 = capsys.readouterr().out + capsys.readouterr().err
        assert "Not signed in" not in out2 and srv2.url in out2
        assert rc2 in (0, 1)
    finally:
        srv2.close()
