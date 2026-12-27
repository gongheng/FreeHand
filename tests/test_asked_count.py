"""Counting the person's turns for the next message number must agree with the timeline."""
import json

from freehand import control, export, session


def append_journal(d, *events):
    (d / "log").mkdir(parents=True, exist_ok=True)
    with (d / "log" / "journal.jsonl").open("a", encoding="utf-8") as stream:
        for event in events:
            stream.write((event if isinstance(event, str) else json.dumps(event)) + "\n")


def timeline_count(d):
    return len([e for e in export.timeline(d) if e["kind"] == "user" and not e.get("queued")])


def test_asked_count_matches_timeline_across_journal_edges(tmp_path):
    events = [
        dict(kind="user", text="one", ts=1),
        dict(kind="user", text="typed while working", queued=True, ts=2),
        dict(kind="user", text="[harness] shared", context_only=True, ts=3),
        dict(kind="assistant", text="answer", ts=4),
        dict(kind="tool_call", tool="bash", args=json.dumps({"command": "true"})),
        dict(kind="tool_result", tool="bash", exit_code=0),
        dict(kind="reasoning", text="thinking"),
        dict(kind="transcript_edit", when="between turns", items_before=4, items_after=2),
        dict(kind="user", text="two", ts=5),
        dict(kind="user", text="three", ts=6),
        dict(kind="rewind", users=1),
        dict(kind="user", text="replacement", ts=7),
        dict(kind="rewind", users=50),
        dict(kind="rewind", users=0),
        dict(kind="user", text="four", ts=8),
        dict(kind="user", text="queued after", queued=True, ts=9),
    ]
    d = tmp_path / "session"
    append_journal(d, *events)
    assert export.asked_count(d) == timeline_count(d) == 1


def test_asked_count_matches_timeline_for_empty_missing_and_malformed_journals(tmp_path):
    missing = tmp_path / "missing"
    assert export.asked_count(missing) == timeline_count(missing) == 0
    empty = tmp_path / "empty"
    (empty / "log").mkdir(parents=True)
    (empty / "log" / "journal.jsonl").write_text("", encoding="utf-8")
    assert export.asked_count(empty) == timeline_count(empty) == 0
    d = tmp_path / "malformed"
    append_journal(
        d,
        "",
        "not json",
        json.dumps({"kind": "user", "text": "cut off"})[:-1],
        {"kind": "unknown"},
        {"no_kind": True},
        {"kind": "user", "text": "first"},
        {"kind": "rewind", "users": None},
        json.dumps({"text": "odd order", "kind": "user"}),
        json.dumps({"kind": "user", "text": "compact"}, separators=(",", ":")),
    )
    assert export.asked_count(d) == timeline_count(d) == 2


def test_controller_asked_count_matches_asked_list_and_skips_the_timeline(tmp_path, monkeypatch):
    d = session.create(tmp_path, interactive=True)
    c = control.Controller(d, tmp_path)
    c.closed = True
    try:
        append_journal(
            d,
            dict(kind="user", text="one"),
            dict(kind="user", text="queued", queued=True),
            dict(kind="user", text="context", context_only=True),
            dict(kind="transcript_edit", when="between turns", items_before=3, items_after=1),
            dict(kind="user", text="two"),
            dict(kind="rewind", users=1),
            dict(kind="user", text="three"),
        )
        assert c.asked_count() == len(c.asked()) == 2
        monkeypatch.setattr(export, "timeline", lambda *a, **k: (_ for _ in ()).throw(AssertionError("timeline")))
        monkeypatch.setattr(export, "_known_calls", lambda *a, **k: (_ for _ in ()).throw(AssertionError("known")))
        assert c.asked_count() == 2
    finally:
        c.closed = True
