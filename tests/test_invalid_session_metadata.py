"""One malformed metadata file must not prevent other saved sessions from being listed."""
from __future__ import annotations

import json

import pytest

from freehand import session


@pytest.mark.parametrize("bad", [None, [], "broken", 42])
def test_invalid_session_record_is_skipped_without_hiding_healthy_sessions(tmp_path, bad):
    healthy = session.create(tmp_path, interactive=True)
    session.set_title(healthy, "Healthy")
    (healthy / "messages.json").write_text('[{"time": 1, "text": "hello"}]')
    broken = session.sessions_dir() / "broken"
    broken.mkdir()
    (broken / "session.json").write_text(json.dumps(bad))
    assert [item["id"] for item in session.all_sessions()] == [healthy.name]


@pytest.mark.parametrize("bad", [None, [], "broken", 42])
def test_invalid_runtime_metadata_keeps_the_session_available(tmp_path, bad):
    saved = session.create(tmp_path, interactive=True)
    session.set_title(saved, "Saved")
    (saved / "messages.json").write_text('[{"time": 1, "text": "hello"}]')
    (saved / ".state").mkdir(exist_ok=True)
    (saved / ".state" / "meta.json").write_text(json.dumps(bad))
    item = session.info(saved)
    assert item["title"] == "Saved"
    assert item["meta"] == {}
    assert item["has_messages"] is True


def test_bare_list_transcript_keeps_title_and_forks(tmp_path):
    saved = session.create(tmp_path, interactive=True)
    (saved / "messages.json").write_text('[{"time": 1, "text": "hello"}]')
    (saved / "transcript.json").write_text(
        json.dumps([{"role": "user", "content": "hello from a bare list"}])
    )

    assert session.first_user_text(saved) == "hello from a bare list"
    rows = session.all_sessions()
    assert [r["id"] for r in rows] == [saved.name]
    assert rows[0]["title"] == "hello from a bare list"

    branch = session.fork(saved)
    assert json.loads((branch / "transcript.json").read_text()) == {
        "items": [{"role": "user", "content": "hello from a bare list"}]
    }


@pytest.mark.parametrize(
    "bad_transcript",
    [
        None,
        {"items": 5},
        {"items": [1]},
        [{"role": "user", "content": 123}],
    ],
)
def test_malformed_transcript_shape_does_not_crash_listing_or_fork(tmp_path, bad_transcript):
    saved = session.create(tmp_path, interactive=True)
    (saved / "messages.json").write_text('[{"time": 1, "text": "hello"}]')
    (saved / "transcript.json").write_text(json.dumps(bad_transcript))

    assert session.first_user_text(saved) == ""
    rows = session.all_sessions()
    assert [r["id"] for r in rows] == [saved.name]
    assert rows[0]["title"] == ""

    branch = session.fork(saved)
    expected_items = (
        [{"role": "user", "content": 123}]
        if isinstance(bad_transcript, list)
        else []
    )
    assert json.loads((branch / "transcript.json").read_text()) == {"items": expected_items}
