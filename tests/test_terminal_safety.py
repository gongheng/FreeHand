"""Terminal control sequences from the model or a command are shown as text, never acted on."""
from __future__ import annotations

from fakes import FakeResponses, call, say
from repl_driver import Driver, wait_until
from freehand import session, ui

CLEAR = "\x1b[2J"
CLIPBOARD = "\x1b]52;c;cGFzdGVk\x1b\\"
HYPERLINK = "\x1b]8;;https://evil.example\x1b\\"


def test_clean_keeps_text_newlines_and_tabs_but_no_terminal_sequences():
    assert ui.clean(f"a{CLEAR}b{CLIPBOARD}c{HYPERLINK}link\x1b]8;;\x1b\\") == "abclink"
    assert ui.clean("one\ntwo\tthree") == "one\ntwo\tthree"


def test_escapes_in_a_reply_and_a_command_are_shown_as_text(tmp_path):
    srv = FakeResponses([
        [call("bash", 1, command="printf '\\033[2J\\033]52;c;cGFzdGVk\\033\\\\\\n'")],
        [say(f"A {CLEAR}reply {HYPERLINK}link")],
    ])
    try:
        session.save_setting("api_base", srv.url)
        drv = Driver(session.create(tmp_path, interactive=True), tmp_path)
        drv.turn("run it")
        wait_until(lambda: "reply" in drv.out and "link" in drv.out, what="the reply")
        drv.quit()
        out = drv.out
    finally:
        srv.close()
    assert "\x1b" not in out                       # neither the command's output nor the reply carried any through
    assert "reply" in out and "link" in out
