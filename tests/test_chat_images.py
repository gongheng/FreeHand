"""Malformed image wrappers must not poison Chat Completions requests or resumed conversations (#70)."""
from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from fake_providers import FakeChat
from fakes import load_runtime, make_session, meta, transcript
from freehand.runtime import providers


DATA = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0u0AAAAASUVORK5CYII="
URL = "data:image/png;base64," + DATA
NATIVE = {"type": "image_url", "image_url": {"url": URL}}
MISSING_URL = "Failed to deserialize the JSON body into the target type: messages[1].content: missing field `url`"
UNAVAILABLE = "[harness] image not sent: missing or invalid image URL or source."
FORMS = [
    pytest.param(NATIVE, id="native"),
    pytest.param({"type": "image_url", "image_url": NATIVE}, id="nested"),
    pytest.param({"type": "image_url", "image_url": {"image_url": NATIVE}}, id="deeply-nested"),
    pytest.param({"type": "image_url", "image_url": URL}, id="bare-url"),
    pytest.param({"type": "input_image", "image_url": URL}, id="responses"),
    pytest.param({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": DATA}},
                 id="anthropic-base64"),
    pytest.param({"type": "image", "source": {"type": "url", "url": URL}}, id="anthropic-url"),
]


def messages(block):
    return [{"role": "user", "content": [{"type": "text", "text": "Keep the investigation."}, block]}]


def parts(items):
    return [p for item in items if isinstance(item.get("content"), list) for p in item["content"]]


def body(items, **config):
    agent = SimpleNamespace(items=items, cfg={"model": "deepseek-v4-pro", **config}, prompt="test", tools=[])
    return providers.Chat().body(agent)["messages"][1:]


def edit_command(additions):
    return "\n".join([
        "python3 - <<'PY'", "import json, os", "from pathlib import Path",
        "p = Path(os.environ['FREEHAND_SESSION']) / 'transcript.json'", "t = json.loads(p.read_text())",
        f"t['items'].extend(json.loads({json.dumps(additions)!r}))", "p.write_text(json.dumps(t))", "PY"])


def journal(h):
    return [json.loads(line) for line in (h / "log" / "journal.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("block", FORMS)
def test_image_shapes_are_normalized_only_on_the_wire(block):
    items = messages(copy.deepcopy(block))
    original = copy.deepcopy(items)
    assert body(items) == messages(NATIVE)
    assert items == original
    assert body(items) == messages(NATIVE)


def test_responses_text_parts_are_normalized_on_the_wire():
    items = [{"role": "user", "content": [
        {"type": "input_text", "text": "渲染检查：手册首屏截图"},
        {"type": "input_image", "image_url": URL}]}]
    original = copy.deepcopy(items)
    assert body(items) == [{"role": "user", "content": [
        {"type": "text", "text": "渲染检查：手册首屏截图"}, NATIVE]}]
    assert items == original


@pytest.mark.parametrize("block", [
    {"type": "image_url", "image_url": {"url": "https://example.invalid/a.png", "detail": "low"}},
    {"type": "image_url", "image_url": {"url": URL, "detail": "high"}, "cache_control": {"type": "ephemeral"}},
])
def test_native_images_keep_urls_bytes_details_and_cache_markers(block):
    items = messages(block)
    original = copy.deepcopy(items)
    assert body(items) == original and items == original


@pytest.mark.parametrize("block", [
    {"type": "input_image", "image_url": URL, "detail": "high"},
    {"type": "image_url", "image_url": URL, "detail": "high"},
    {"type": "image_url", "image_url": {"type": "image_url", "image_url": {"url": URL, "detail": "high"}}},
])
def test_repaired_images_keep_detail_and_cache_control(block):
    items = messages({**block, "cache_control": {"type": "ephemeral"}})
    original = copy.deepcopy(items)
    assert parts(body(items))[-1] == {
        "type": "image_url", "image_url": {"url": URL, "detail": "high"},
        "cache_control": {"type": "ephemeral"}}
    assert items == original


@pytest.mark.parametrize("block", [
    {"type": "image_url"}, {"type": "image_url", "image_url": None},
    {"type": "image_url", "image_url": ""}, {"type": "image_url", "image_url": []},
    {"type": "image_url", "image_url": {"url": 42}},
    {"type": "image_url", "image_url": {"url": ""}},
    {"type": "image_url", "image_url": {"image_url": {"image_url": []}}},
    {"type": "input_image", "image_url": {}},
    {"type": "image", "source": None}, {"type": "image", "source": []},
    {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": ""}},
    {"type": "image", "source": {"type": "base64", "media_type": "image/svg+xml", "data": "AAAA"}},
    {"type": "image", "source": {"type": "url", "url": 42}},
])
def test_unusable_images_become_text_without_changing_original_items(block):
    items = messages({**block, "cache_control": {"type": "ephemeral"}})
    original = copy.deepcopy(items)
    assert parts(body(items))[-1] == {"type": "text", "text": UNAVAILABLE,
                                     "cache_control": {"type": "ephemeral"}}
    assert items == original


def test_only_content_images_are_changed():
    items = [
        {"role": "assistant", "content": "", "reasoning_content": "keep reasoning", "tool_calls": [
            {"id": "call1", "type": "function", "function": {"name": "bash", "arguments": json.dumps(NATIVE)}}]},
        {"role": "tool", "tool_call_id": "call1", "content": json.dumps({"type": "image_url"})},
        {"role": "user", "content": [{"type": "text", "text": "keep text"},
                                     {"type": "input_audio", "input_audio": {"data": "AAAA", "format": "wav"}}]},
    ]
    original = copy.deepcopy(items)
    assert body(items) == original and items == original


def test_openrouter_cache_marking_follows_normalization_without_changing_items():
    items = messages({"type": "image_url", "image_url": URL})
    original = copy.deepcopy(items)
    sent = body(items, api_base="https://openrouter.ai/api/v1", model="anthropic/claude-opus-5-5")
    assert parts(sent)[-1] == {**NATIVE, "cache_control": {"type": "ephemeral"}}
    assert items == original


@pytest.mark.parametrize("block", FORMS + [pytest.param({"type": "image_url"}, id="unusable")])
@pytest.mark.parametrize("edited", [False, True], ids=["resumed", "edited"])
def test_strict_gateway_accepts_images_and_continue_after_restart(tmp_path, block, edited):
    additions = messages(copy.deepcopy(block))

    def strict(request):
        for p in parts(request["messages"]):
            if p.get("type") not in ("text", "image_url"):
                return "error", 422, {"error": {"message": MISSING_URL}}
            if p.get("type") == "image_url" and p.get("image_url") != {"url": URL}:
                return "error", 422, {"error": {"message": MISSING_URL}}
        return {"content": "accepted"}

    edit = {"tool_calls": [("bash", {"command": edit_command(additions)})]}
    srv = FakeChat(([edit] if edited else []) + [strict] * 5)
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", model="deepseek-v4-pro", auth="none", max_turns=5)
        mod = load_runtime(h)
        agent = mod.Agent(h)
        agent.start()
        if not edited:
            agent.items.extend(copy.deepcopy(additions))
            agent.save_transcript()
            agent.save_meta()
            agent = mod.Agent(h)
        assert agent.run() == 0
        assert agent.submit("continue") == ("replied", "accepted")
        agent = mod.Agent(h)
        agent.start()
        assert agent.submit("continue after restart") == ("replied", "accepted")
    finally:
        srv.close()
    assert len(srv.requests) == (4 if edited else 3)
    assert meta(h)["status"] == "idle"
    assert block in parts(transcript(h))
    assert not [e for e in journal(h) if e["kind"] in ("image_strip", "transcript_revert")]
    for request in srv.requests[1 if edited else 0:]:
        sent = parts(request["messages"])
        assert {"type": "text", "text": "Keep the investigation."} in sent
        assert (NATIVE if block.get("image_url") or block.get("source") else
                {"type": "text", "text": UNAVAILABLE}) in sent


@pytest.mark.parametrize("block", FORMS)
def test_rejected_image_data_is_removed_even_when_transcript_uses_another_shape(tmp_path, block):
    srv = FakeChat([("error", 422, {"error": {"message": "invalid image data"}}), {"content": "recovered"}])
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", model="fake", auth="none")
        agent = load_runtime(h).Agent(h)
        agent.start()
        agent.items.extend(messages(copy.deepcopy(block)))
        agent.save_transcript()
        agent.save_meta()
        assert agent.run() == 0
    finally:
        srv.close()
    assert len(srv.requests) == 2 and meta(h)["finish_summary"] == "recovered"
    assert NATIVE in parts(srv.requests[0]["messages"])
    assert not any(p.get("type") in ("image_url", "image", "input_image") for p in parts(transcript(h)))
    assert {"type": "text", "text": providers.IMAGE_REMOVED} in parts(srv.requests[1]["messages"])
    assert len([e for e in journal(h) if e["kind"] == "image_strip"]) == 1


@pytest.mark.parametrize("rejection", [
    MISSING_URL, "messages[1].content: unknown variant `unsupported_attachment`",
])
@pytest.mark.parametrize("resumed", [False, True])
def test_422_content_schema_rejection_reverts_only_a_pending_edit(tmp_path, rejection, resumed):
    additions = messages({"type": "unsupported_attachment"})
    edit = {"tool_calls": [("bash", {"command": edit_command(additions)})]}
    error = ("error", 422, {"error": {"message": rejection}})
    srv = FakeChat([edit, error, {"content": "recovered"}])
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", model="fake", auth="none",
                         max_turns=1 if resumed else 5)
        mod = load_runtime(h)
        agent = mod.Agent(h)
        if resumed:
            assert agent.run() == 0
            assert meta(h)["transcript_edit_pending"]
            config = json.loads((h / "config.json").read_text())
            (h / "config.json").write_text(json.dumps({**config, "max_turns": 5}))
            agent = mod.Agent(h)
        assert agent.run() == 0
    finally:
        srv.close()
    assert len(srv.requests) == 3 and meta(h)["finish_summary"] == "recovered"
    assert not meta(h)["transcript_edit_pending"]
    assert not any(p.get("type") == "unsupported_attachment" for p in parts(transcript(h)))
    assert len([e for e in journal(h) if e["kind"] == "transcript_revert"]) == 1
    assert "HTTP 422" in json.dumps(srv.requests[-1]["messages"])


def test_422_missing_tool_call_id_restores_last_accepted_transcript(tmp_path):
    additions = [{"role": "tool", "content": "result without an id"}]
    edit = {"tool_calls": [("bash", {"command": edit_command(additions)})]}
    rejection = ("Failed to deserialize the JSON body into the target type: messages[121]: "
                 "missing field `tool_call_id` at line 1 column 153954")
    error = ("error", 422, {"error": {"message": rejection}})
    srv = FakeChat([edit, error, {"content": "recovered"}])
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", model="fake", auth="none", max_turns=5)
        assert load_runtime(h).Agent(h).run() == 0
    finally:
        srv.close()
    assert len(srv.requests) == 3 and meta(h)["finish_summary"] == "recovered"
    assert not meta(h)["transcript_edit_pending"]
    assert not any(item.get("role") == "tool" and not item.get("tool_call_id") for item in transcript(h))
    assert len([e for e in journal(h) if e["kind"] == "transcript_revert"]) == 1
    assert "HTTP 422" in json.dumps(srv.requests[-1]["messages"])


@pytest.mark.parametrize("message,reverted", [
    ("tools[0]: missing field `name`", False),
    ("reasoning_effort: invalid value", False),
    ("messages[1].content: exceeds the service size limit", False),
    ("missing field `url`", False),
    ("messages[1]: unknown variant `input_text`, expected one of `text`, `image_url`, `file`", True),
    (MISSING_URL, True),
])
def test_422_recovery_is_bounded_and_unrelated_errors_do_not_revert(tmp_path, message, reverted):
    additions = messages(NATIVE)
    edit = {"tool_calls": [("bash", {"command": edit_command(additions)})]}
    error = ("error", 422, {"error": {"message": message}})
    srv = FakeChat([edit, error, error, error])
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", model="fake", auth="none", max_turns=5)
        assert load_runtime(h).Agent(h).run() == 1
    finally:
        srv.close()
    assert len(srv.requests) == (3 if reverted else 2)
    assert (NATIVE in parts(transcript(h))) == (not reverted)
    assert len([e for e in journal(h) if e["kind"] == "transcript_revert"]) == int(reverted)
    assert not any(e["kind"] == "image_strip" for e in journal(h))


def test_a_schema_error_naming_image_url_is_not_an_image_rejection(tmp_path):
    message = ("Failed to deserialize the JSON body into the target type: messages[1]: unknown variant "
               "`input_text`, expected one of `text`, `image_url`, `file`")
    error = ("error", 422, {"error": {"message": message}})
    srv = FakeChat([error, error, error])
    try:
        h = make_session(tmp_path, srv.url, provider="openai-chat", model="fake", auth="none", max_turns=5)
        agent = load_runtime(h).Agent(h)
        agent.start()
        agent.items.extend(messages(NATIVE))
        agent.save_transcript()
        agent.save_meta()
        assert agent.run() == 1
    finally:
        srv.close()
    assert len(srv.requests) == 1
    assert NATIVE in parts(transcript(h))
    assert not [e for e in journal(h) if e["kind"] == "image_strip"]


def test_runtime_changes_stay_python39_compatible():
    for name in ("providers.py", "agent.py"):
        ast.parse(Path(providers.__file__).with_name(name).read_text(), feature_version=(3, 9))
