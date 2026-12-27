"""Sharing an export must not bring back discarded messages or attachments."""
from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import pytest

from freehand import control, export, session
from freehand.runtime.agent import Agent


@pytest.mark.parametrize("separator", [" ", "\u2028", "\u2029", "\x85"])
def test_markdown_rewinds_before_rendering_even_with_unicode_separators(tmp_path, separator):
    d = session.create(tmp_path, interactive=True)
    a = Agent(d)
    a.journal("user", text="First")
    a.journal("user", text="Kept follow-up", queued=True)
    a.journal("user", text="Kept context", context_only=True)
    a.journal("user", text=f"Discard{separator}this")
    a.journal("assistant", text="Discarded answer")
    a.journal("user", text="Discarded follow-up", queued=True)
    a.journal("tool_call", tool="bash", args=json.dumps({"command": "echo Discarded"}))
    a.journal("rewind", users=1)
    a.journal("user", text="Discarded replacement")
    a.journal("rewind", users=1)
    a.journal("user", text="Final version")
    text = session.export_markdown(d)
    assert "Discard" not in text and "````console" not in text
    assert "Kept follow-up" in text and "Kept context" in text and "Final version" in text


@pytest.mark.parametrize("missing", [False, True])
@pytest.mark.parametrize("branch", [False, True])
def test_html_and_history_use_original_image_numbers_even_when_messages_share_a_timestamp(tmp_path, missing, branch):
    d = session.create(tmp_path, interactive=True)
    images = [b"\x89PNG\r\n\x1a\n" + bytes([i]) * 32 for i in range(4)]
    first = export.store_image(d, images[0])
    for data in images[1:3]:
        export.store_image(d, data)
    if missing:
        first.unlink()
    agent = Agent(d)
    agent.journal("user", text="First", images=1, ts=1)
    agent.journal("user", text="Discarded", images=2, ts=1)
    if branch:
        d = session.fork(d, rewind_users=1)
        agent = Agent(d)
    else:
        agent.journal("rewind", users=1)
    export.store_image(d, images[3])
    agent.journal("user", text="Replacement", images=1, ts=1)
    users = [e for e in control.history(d) if e["type"] == "user"]
    assert [(e["text"], e["pictures"]) for e in users] == [
        ("First", [] if missing else ["0001.png"]), ("Replacement", ["0004.png"])]
    page = export.export_html(d)
    embedded = [base64.b64decode(data) for data in re.findall(r'src="data:image/png;base64,([^"]+)"', page)]
    assert "Discarded" not in page and "Replacement" in page
    assert embedded == ([images[3]] if missing else [images[0], images[3]])


def test_rewind_to_start_discards_all_previous_turns(tmp_path):
    d = session.create(tmp_path, interactive=True)
    agent = Agent(d)
    agent.journal("user", text="Discarded")
    agent.journal("assistant", text="Discarded answer")
    agent.journal("rewind", users=0)
    agent.journal("user", text="New conversation")
    for text in (session.export_markdown(d), export.export_html(d)):
        assert "Discarded" not in text and "New conversation" in text


def test_html_shows_what_the_person_sent_as_a_bubble_on_the_right_and_links_in_a_colour_of_the_theme(tmp_path):
    d = session.create(tmp_path, interactive=True)
    agent = Agent(d)
    agent.journal("user", text="Convert <this> file")
    agent.journal("assistant", text="See [the csv module](https://docs.python.org/3/library/csv.html).")
    agent.journal("user", text="And the tests", queued=True)
    page = export.export_html(d)
    assert '<div class="entry mine"><div class="you">Convert &lt;this&gt; file</div></div>' in page
    # the side it is on says whose it is; only a message sent while the model worked is still named
    assert [label for label in re.findall(r'<div class="label">([^<]*)</div>', page)] == ["Sent while the model worked"]
    rule = re.search(r"\n\.you \{([^}]*)\}", page).group(1)
    assert "max-width:80%" in rule and "border-left" not in rule
    assert ".mine { display:flex; flex-direction:column; align-items:flex-end; }" in page
    # a browser's own link blue cannot be read on the dark page, so each theme names its own
    assert "a { color:var(--link);" in page and len(re.findall(r"--link:#[0-9a-f]{6}", page)) == 2


def journal_turn(agent, reply="Done.", **step):
    agent.journal("user", text="Fix it", ts=100)
    agent.journal("assistant", text="Looking first.", ts=101)
    agent.journal("tool_call", tool="bash", args=json.dumps({"command": "cat a.py", **step}))
    agent.journal("tool_result", tool="bash", exit_code=0, duration_s=0.2)
    agent.journal("tool_call", tool="bash", args=json.dumps({"command": "false"}))
    agent.journal("tool_result", tool="bash", exit_code=1, duration_s=0.1)
    if reply:
        agent.journal("assistant", text=reply, ts=165)


def test_html_folds_a_turns_work_into_a_line_and_leaves_the_reply_out_of_it(tmp_path):
    d = session.create(tmp_path, interactive=True)
    journal_turn(Agent(d), description="Read the module")
    page = export.export_html(d)
    line = ('<summary><span>Worked for 1m 05s</span><span>2 steps</span>'
            '<span>1 failed</span></summary>')
    assert f'<details class="entry work">{line}' in page
    work, after = page.split('<details class="entry work">')[1].split("<p>Done.</p>")
    assert "Looking first." in work and work.rstrip().endswith('</details>\n<div class="entry reply">')
    # what the model said a command was for names it; one it said nothing about is named by the command
    assert '<span class="name">Read the module</span><span class="side">0.2s</span>' in work
    assert '<span class="name"><code>false</code></span><span class="side bad">exit 1 · 0.1s</span>' in work


def test_html_leaves_work_without_a_reply_open_and_an_interrupted_step_is_not_a_failed_one(tmp_path):
    d = session.create(tmp_path, interactive=True)
    agent = Agent(d)
    agent.journal("user", text="Fix it")                     # no clock in it: no time is made up
    agent.journal("tool_call", tool="bash", args=json.dumps({"command": "sleep 9"}))
    agent.journal("interrupt")
    page = export.export_html(d)
    assert '<details class="entry work" open><summary><span>Worked' in page and "<span>1 step</span></summary>" in page
    assert '<span class="side">interrupted</span>' in page and "failed" not in page.split("</style>")[1]


def test_html_colours_code_and_keeps_only_the_words_of_a_link_to_a_file(tmp_path):
    d = session.create(tmp_path, interactive=True)
    agent = Agent(d)
    agent.journal("user", text="Show me")
    agent.journal("assistant", text="In [`app.py`](/Users/me/app.py), see [docs](https://x.dev):\n\n"
                                    "```python\nreturn '<b>'  # why\n```\n\n```nonsense\na < b\n```\n")
    page = export.export_html(d)
    assert "In <code>app.py</code>, see <a href=\"https://x.dev\">docs</a>" in page and "/Users/me" not in page
    assert '<div class="lang">python</div>' in page and '<span class="t-k">return</span>' in page
    assert '<span class="t-s">&lt;b&gt;</span>' in page and '<span class="t-c"># why</span>' in page
    assert "<code>a &lt; b</code>" in page                   # a language nothing knows is still shown, escaped


def test_html_has_the_colours_of_the_app():
    css = (Path(export.__file__).parent / "web" / "app.css").read_text(encoding="utf-8")
    light = css[css.index(":root {"):css.index("@media (prefers-color-scheme: dark)")]
    dark = css[css.index(':root[data-theme="dark"] {'):]
    links = re.findall(r"--link: (#[0-9a-f]{6})", css)
    for block, palette, link in ((light, export.LIGHT, links[0]), (dark, export.DARK, links[1])):
        for name, value in palette.items():
            found = link if name == "link" else re.search(rf"--{name}: (#[0-9a-f]{{6}})", block).group(1)
            assert found == value, name
