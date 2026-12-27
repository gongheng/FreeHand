"""An explicit local image is a snapshot of what was seen, not a live link to a changing file."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path

import pytest

from fake_providers import FakeChat
from fakes import FakeResponses, make_session, say, transcript
from freehand import session
from freehand.runtime import providers
from freehand.runtime.agent import Agent
from test_anthropic_images import GIF, JPEG, PNG, WEBP


def picture(url):
    return {"type": "image_url", "image_url": {"url": url, "detail": "low"}}


def add(h, *parts):
    path = h / "transcript.json"
    items = transcript(h) if path.exists() else []
    items.append({"role": "user", "content": [{"type": "text", "text": "inspect"}, *parts]})
    path.write_text(json.dumps({"items": items}))


def sent_images(body):
    return [p["image_url"] for m in body["messages"] if isinstance(m.get("content"), list)
            for p in m["content"] if p.get("type") == "image_url"]


def test_snapshot_is_stable_across_edits_restarts_and_same_name_reuse(tmp_path):
    srv = FakeChat([{"content": "ok"}] * 3)
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", auth="none")
        path = tmp_path / "work" / "screen shot.png"
        path.write_bytes(PNG)
        a = Agent(h)
        a.start()
        add(h, picture(path.as_uri()), picture(path.name))
        assert a.submit("inspect")[0] == "replied"
        first = sent_images(srv.requests[0])
        assert len(first) == 2 and first[0] == first[1]
        assert first[0] == {"url": "data:image/png;base64," + base64.b64encode(PNG).decode(), "detail": "low"}
        assert len(list((h / "image-blobs").iterdir())) == 1
        assert "base64" not in (h / "transcript.json").read_text()
        path.write_bytes(PNG + b"second")
        add(h, picture(str(path)))
        assert a.submit("compare")[0] == "replied"
        both = sent_images(srv.requests[1])
        assert both[:2] == first and both[2] != first[0]
        path.unlink()
        assert Agent(h).run() == 0
        assert sent_images(srv.requests[2]) == both
    finally:
        srv.close()


def test_missing_or_invalid_image_does_not_remove_valid_neighbors(tmp_path):
    srv = FakeResponses([[say("ok")]])
    try:
        h = make_session(tmp_path, srv.url, auth="none")
        work = tmp_path / "work"
        (work / "a.png").write_bytes(PNG)
        (work / "b.png").write_text("not an image")
        agent = Agent(h)
        agent.start()
        agent.items = [agent.provider.user([{"type": "input_image", "image_url": url} for url in
                       ("a.png", "./b.png", "file:///nonexistent/image.png", "https://example.test/ok.png")])]
        agent.save_transcript()
        agent.save_meta()
        assert Agent(h).run() == 0
        parts = srv.requests[0]["input"][0]["content"]
        assert parts[0]["image_url"].startswith("data:image/png;base64,")
        assert [p["type"] for p in parts] == ["input_image", "input_text", "input_text", "input_image"]
        assert parts[3]["image_url"] == "https://example.test/ok.png"
    finally:
        srv.close()


def test_fork_and_provider_switch_replay_the_same_snapshot(tmp_path):
    from freehand.copilot_bridge import history
    from freehand.runtime import imagefiles

    d = session.create(tmp_path, interactive=True, overrides={"provider": providers.CHAT})
    path = tmp_path / "plot.png"
    path.write_bytes(PNG)
    a = Agent(d)
    a.start()
    a.items = [{"role": "user", "content": [picture(path.as_uri())]}]
    a.save_transcript()
    a.save_meta()
    path.unlink()
    branch = session.fork(d)
    other = Agent(branch)
    other.start()
    for target in (providers.RESPONSES, providers.ANTHROPIC, providers.CHAT, providers.COPILOT):
        other.switch_api("demo", target)
        wire = imagefiles.outgoing(other, target)
        assert base64.b64encode(PNG).decode() in json.dumps(wire)
        assert "base64" not in (branch / "transcript.json").read_text()
        if target == providers.COPILOT:
            blob = history(wire)[0]["data"]["attachments"][0]
            assert base64.b64decode(blob["data"]) == PNG


@pytest.mark.parametrize("bad", ["file://other-host/shot.png", "file:///etc/shot.png", "freehand-image:invalid"])
def test_only_explicit_local_user_attachments_are_read(tmp_path, bad):
    srv = FakeChat([{"content": "ok"}])
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", auth="none")
        add(h, picture(bad), {"type": "text", "text": "file:///tmp/text.png"})
        a = Agent(h)
        a.start()
        a.save_meta()
        assert a.run() == 0
        sent = srv.requests[0]["messages"][1]["content"]
        assert sent[1]["type"] == "text" and "image not sent" in sent[1]["text"]
        assert sent[2]["text"] == "file:///tmp/text.png"
        assert not (h / "image-blobs").exists()
    finally:
        srv.close()


def test_oversize_and_damaged_snapshots_are_not_sent(tmp_path):
    srv = FakeChat([{"content": "ok"}] * 2)
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", auth="none", image_max_bytes=len(PNG))
        work = tmp_path / "work"
        (work / "small.png").write_bytes(PNG)
        (work / "large.png").write_bytes(PNG + b"oversize")
        a = Agent(h)
        a.start()
        add(h, picture("small.png"), picture("large.png"))
        assert a.submit("inspect")[0] == "replied"
        assert len(sent_images(srv.requests[0])) == 1
        next((h / "image-blobs").iterdir()).write_bytes(PNG + b"changed")
        assert a.submit("next")[0] == "replied"
        assert not sent_images(srv.requests[1])
    finally:
        srv.close()


def test_legacy_history_resolves_localhost_uri_before_first_request(tmp_path):
    srv = FakeChat([{"content": "ok"}])
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", auth="none")
        path = tmp_path / "work" / "plot #1.png"
        path.write_bytes(PNG)
        add(h, picture(path.as_uri().replace("file:///", "FILE://localhost/")))
        Agent(h).save_meta()
        assert Agent(h).run() == 0
        assert sent_images(srv.requests[0])[0]["url"].endswith(base64.b64encode(PNG).decode())
        assert "freehand-image:" in json.dumps(transcript(h))
    finally:
        srv.close()


@pytest.mark.parametrize("damaged", [PNG[:8], PNG[:-1], PNG[:-13] + bytes([PNG[-13] ^ 1]) + PNG[-12:],
                                     JPEG[:-2], GIF[:-1], WEBP[:-1]],
                         ids=["header", "png", "png-crc", "jpeg", "gif", "webp"])
def test_damaged_local_image_is_not_frozen_or_sent_beside_a_valid_image(tmp_path, damaged):
    srv = FakeChat([{"content": "ok"}] * 2)
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", auth="none")
        work = tmp_path / "work"
        (work / "good.png").write_bytes(PNG)
        (work / "partial").write_bytes(damaged)
        agent = Agent(h)
        agent.start()
        add(h, picture("partial"), picture("good.png"))
        assert agent.submit("inspect")[0] == "replied"
        assert Agent(h).run() == 0
        assert len(srv.requests) == 2
        for body in srv.requests:
            assert sent_images(body) == [{"url": "data:image/png;base64," + base64.b64encode(PNG).decode(),
                                          "detail": "low"}]
            assert "image not sent" in json.dumps(body["messages"])
        assert [p.read_bytes() for p in (h / "image-blobs").iterdir()] == [PNG]
    finally:
        srv.close()


def test_old_snapshot_of_an_incomplete_png_is_skipped_on_resume(tmp_path):
    srv = FakeChat([{"content": "ok"}] * 2)
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", auth="none")
        # A previous version froze the incomplete image, so its digest still matches the file.
        damaged = PNG[:8]
        digest = hashlib.sha256(damaged).hexdigest()
        (h / "image-blobs").mkdir()
        (h / "image-blobs" / digest).write_bytes(damaged)
        add(h, picture("freehand-image:" + digest))
        Agent(h).save_meta()
        assert Agent(h).run() == 0
        agent = Agent(h)
        agent.start()
        assert agent.submit("continue")[0] == "replied"
        assert len(srv.requests) == 2
        for body in srv.requests:
            assert not sent_images(body)
            assert "image not sent" in json.dumps(body["messages"])
    finally:
        srv.close()


def test_drive_paths_are_not_urls_and_file_urls_keep_the_drive(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from freehand.runtime import imagefiles
    monkeypatch.setattr(imagefiles.osutil, 'WINDOWS', True)
    read = []
    def capture(url, *args):
        read.append(url)
        return PNG
    monkeypatch.setattr(imagefiles, 'local_data', capture)
    paths = [r'C:\demo\test.png', 'D:/demo/test.png']
    items = [{'role': 'user', 'content': [picture(p) for p in paths + ['https://example.invalid/sample.png']]}]
    agent = SimpleNamespace(items=items, h=tmp_path, cfg={}, provider=SimpleNamespace(name=providers.CHAT))
    imagefiles.capture(agent)
    assert read == paths
    assert imagefiles._local_path('file:///D:/demo/a%20b.png') == 'D:/demo/a b.png'
    with pytest.raises(ValueError):
        imagefiles._local_path('file:////remote/share/a.png')
    with pytest.raises(ValueError):
        imagefiles._local_path(r'\\remote\share\demo.png')


def test_storage_refuses_directory_reparse_points_and_retries_replace(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from freehand.runtime import imagefiles, osutil
    folder = tmp_path / imagefiles.DIRECTORY
    folder.mkdir()
    with monkeypatch.context() as m:
        real = Path.lstat
        m.setattr(osutil, 'WINDOWS', True)
        m.setattr(Path, 'lstat', lambda p: SimpleNamespace(st_reparse_tag=0xa0000003) if p == folder else real(p))
        with pytest.raises(ValueError, match='storage directory'):
            imagefiles._store(tmp_path, PNG)
    calls = []
    replace = os.replace
    def temporarily_locked(src, dst):
        calls.append(dst)
        if len(calls) == 1:
            raise PermissionError('busy')
        replace(src, dst)
    monkeypatch.setattr(osutil, 'WINDOWS', True)
    monkeypatch.setattr(os, 'replace', temporarily_locked)
    assert imagefiles._store(tmp_path, PNG).startswith(imagefiles.PREFIX)
    assert len(calls) == 2 and calls[0].read_bytes() == PNG
