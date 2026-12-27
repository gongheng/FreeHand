"""Tests for a user status-line command shown above the terminal footer (issue #697)."""
from __future__ import annotations

import json
import shlex
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from prompt_toolkit.document import Document
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.utils import get_cwidth

from fakes import FakeResponses, say
from repl_driver import Driver, wait_until
from test_terminal import Sized, plain
from freehand import hooks, session, style, tui


def _command(script: Path) -> str:
    return shlex.join([Path(sys.executable).as_posix(), script.as_posix()])


def test_status_line_config_parsing(tmp_path):
    assert hooks.status_line_command() is None

    session.save_setting("status_line", "  echo hi  ")
    assert hooks.status_line_command() == {
        "command": "echo hi",
        "timeout_s": hooks.DEFAULT_FOOTER_TIMEOUT_S,
        "refresh_s": None,
    }

    session.save_setting("status_line", {"command": "python3 line.py", "timeout_s": 2.5, "refresh_s": 30})
    assert hooks.status_line_command() == {"command": "python3 line.py", "timeout_s": 2.5, "refresh_s": 30.0}

    session.save_setting("status_line", {"command": "   "})
    assert hooks.status_line_command() is None

    session.save_setting("status_line", {"command": "echo ok", "timeout_s": "bad", "refresh_s": -5})
    assert hooks.status_line_command() == {
        "command": "echo ok",
        "timeout_s": hooks.DEFAULT_FOOTER_TIMEOUT_S,
        "refresh_s": None,
    }

    # the boolean status_line of a session's own config is not a command
    session.save_setting("status_line", True)
    assert hooks.status_line_command() is None

    # footer_command stays accepted as the name PR #251 gave it
    session.save_setting("status_line", None)
    session.save_setting("footer_command", {"command": "echo legacy", "timeout_s": 1.0})
    assert hooks.status_line_command() == {"command": "echo legacy", "timeout_s": 1.0, "refresh_s": None}


def test_periodic_status_refresh_has_a_one_second_floor():
    for key in ("footer_command", "status_line"):
        for raw, expected in ((0.001, 1.0), (0, None), (-1, None), (2.5, 2.5)):
            session.save_setting(key, {"command": "echo ok", "refresh_s": raw})
            assert hooks.status_line_command()["refresh_s"] == expected


def test_status_line_settings_do_not_change_existing_hook_timeouts():
    session.save_setting("hooks", {"post_turn": [
        {"command": "echo ok", "timeout_s": t} for t in (0, -5, 0.2, 10, 300, "invalid")
    ]})
    assert [spec["timeout_s"] for spec in hooks.configured("post_turn")] == [1, 1, 1, 10, 120, 15]


def test_status_line_takes_the_first_line_and_clears_on_error_or_timeout(tmp_path):
    state_file = tmp_path / "mode.txt"
    script = tmp_path / "line.py"
    script.write_text(
        "import json, sys, time\n"
        "from pathlib import Path\n"
        "payload = json.load(sys.stdin)\n"
        f"mode = Path({str(state_file)!r}).read_text().strip()\n"
        "if mode == 'ok':\n"
        "    print(f\"m={payload['model']} tok={payload['last_context_tokens']}\")\n"
        "    print('ignored-second-line')\n"
        "elif mode == 'fail':\n"
        "    print('ignored error output')\n"
        "    sys.exit(2)\n"
        "elif mode == 'empty':\n"
        "    print()\n"
        "elif mode == 'slow':\n"
        "    time.sleep(2.0)\n"
        "    print('too late')\n"
    )
    session.save_setting("status_line", {"command": _command(script), "timeout_s": 5.0})

    payload = {"model": "gpt-6.1-sol", "last_context_tokens": 1234}
    updates: list[int] = []
    runner = hooks.StatusLineCommand(lambda: dict(payload), cwd=tmp_path, on_update=lambda: updates.append(1))
    try:
        state_file.write_text("ok")
        runner.trigger()
        wait_until(lambda: runner.line() == "m=gpt-6.1-sol tok=1234", what="initial status line")
        assert len(updates) == 1

        state_file.write_text("fail")
        runner.trigger()
        wait_until(lambda: runner.line() is None, what="cleared on non-zero exit")

        state_file.write_text("ok")
        runner.trigger()
        wait_until(lambda: runner.line() == "m=gpt-6.1-sol tok=1234", what="restored status line")

        session.save_setting("status_line", {"command": _command(script), "timeout_s": 0.2})
        state_file.write_text("slow")
        t0 = time.monotonic()
        runner.trigger()
        assert time.monotonic() - t0 < 0.1                  # trigger() never blocks on a slow command
        wait_until(lambda: runner.line() is None, what="cleared on timeout")

        state_file.write_text("empty")
        spec = {"command": _command(script), "timeout_s": 5.0}
        assert hooks.run_status_line_command(spec, payload, tmp_path) is None
    finally:
        runner.close()


def test_status_line_refreshes_while_idle_and_not_during_a_turn(tmp_path):
    counter_file = tmp_path / "count.txt"
    counter_file.write_text("0")
    script = tmp_path / "tick.py"
    script.write_text(
        "from pathlib import Path\n"
        f"p = Path({str(counter_file)!r})\n"
        "n = int(p.read_text()) + 1\n"
        "p.write_text(str(n))\n"
        "print(f'tick-{n}')\n"
    )
    session.save_setting("status_line", {"command": _command(script), "timeout_s": 2.0,
                                         "refresh_s": 0.12})
    busy = {"on": False}
    runner = hooks.StatusLineCommand(lambda: {"session": "s"}, cwd=tmp_path, idle=lambda: not busy["on"])
    try:
        runner.trigger()
        wait_until(lambda: (runner.line() or "").startswith("tick-"), what="first status line")
        busy["on"] = True
        seen = counter_file.read_text()
        time.sleep(1.2)  # past the minimum refresh interval, while the session is busy
        assert counter_file.read_text() == seen, "refresh ticks wait while a turn is running"
        busy["on"] = False
        wait_until(lambda: counter_file.read_text() != seen, what="refresh after the turn ends")
    finally:
        runner.close()


def test_tui_status_row_preserves_ansi_and_truncates_to_width():
    row = "\x1b]8;;https://example.com\x07link\x1b]8;;\x07\x07 \x1b[1;34m中文测试row\x1b[0m extra"
    host = SimpleNamespace(
        busy=False, palette=style.PALETTES["dark"],
        footer_parts=lambda: ("gpt-6.1-sol", 0.42, "≈$1.23"),
        status_line_text=lambda: row,
        activity=lambda: [], interrupt=lambda: None, on_paste=lambda d: d,
        paste_image=lambda: None, expand_last=lambda: None, take_back=lambda: None,
    )
    area = tui.InputArea(
        host, commands={"/help": "help"}, files=None, history=InMemoryHistory(),
        style=style.pt_style(style.PALETTES["dark"]),
        input=create_pipe_input().__enter__(), output=Sized(20),
    )
    rendered = area._status_row()
    assert "\n" not in plain(rendered)
    assert get_cwidth(plain(rendered)) <= 20
    assert plain(rendered) == "link 中文测试row ext"[:get_cwidth(plain(rendered))]
    assert "\x07" not in plain(rendered)
    # ANSI colors are preserved in the fragments
    assert any("ansiblue" in st and "bold" in st and t == "中" for st, t in rendered)
    # The built-in footer itself is untouched
    assert "gpt-6.1-sol" in plain(area._footer())
    # With no status line the row is empty
    host.status_line_text = lambda: None
    assert area._status_row() == []
    # When the command menu opens, the status row is hidden with the footer
    area.buffer.set_document(Document("/", 1))
    assert area.menu_visible()


def test_interactive_status_line_runs_on_start_and_post_turn_without_model_visibility(tmp_path):
    dump_file = tmp_path / "payloads.jsonl"
    script = tmp_path / "status.py"
    script.write_text(
        "import json, sys\n"
        "p = json.load(sys.stdin)\n"
        f"with open({str(dump_file)!r}, 'a') as f:\n"
        "    f.write(json.dumps(p) + '\\n')\n"
        "print(f\"\\x1b[36m{p['model']}\\x1b[0m {p['status']} tok={p['last_context_tokens']}\")\n"
        "print('second line never shown')\n"
    )
    session.save_setting("status_line", {"command": _command(script), "timeout_s": 5.0})

    srv = FakeResponses([[say("all good")]])
    try:
        d = session.create(tmp_path, interactive=True, overrides={
            "provider": "openai-responses", "api_base": srv.url, "api_key_env": "", "auth": "none",
            "model": "gpt-6.1-sol", "reasoning_effort": "high", "context_window": 400000,
        })
        drv = Driver(d, tmp_path, width=100)
        try:
            wait_until(lambda: bool(drv.app.status_line_text()), what="session start status line")
            assert "second line never shown" not in (drv.app.status_line_text() or "")
            drv.turn("hello")
            wait_until(
                lambda: len(dump_file.read_text().splitlines()) >= 2 and "idle" in (drv.app.status_line_text() or ""),
                what="post_turn status line update",
            )
        finally:
            drv.quit()
    finally:
        srv.close()

    seen_payloads = [json.loads(line) for line in dump_file.read_text().splitlines()]
    assert len(seen_payloads) >= 2
    first, last = seen_payloads[0], seen_payloads[-1]
    assert set(first) == {
        "session", "cwd", "model", "provider", "effort",
        "last_context_tokens", "context_window", "input_tokens", "output_tokens",
        "cost_usd", "elapsed_s", "status",
    }
    assert first["session"] == d.name
    assert first["cwd"] == str(tmp_path)
    assert first["model"] == "gpt-6.1-sol"
    assert first["provider"] == "openai-responses"
    assert first["effort"] == "high"
    assert first["last_context_tokens"] == 0
    assert first["context_window"] == 400000
    assert last["last_context_tokens"] > 0
    assert last["input_tokens"] > 0
    assert last["output_tokens"] > 0
    assert last["cost_usd"] >= 0
    assert last["status"] == "idle"
    assert isinstance(last["elapsed_s"], (int, float))
    # Model never sees status-line output
    sent_json = json.dumps(srv.requests)
    assert "tok=" not in sent_json and "second line never shown" not in sent_json
