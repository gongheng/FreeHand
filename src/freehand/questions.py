"""Questions belong to the interactive host. A late answer is a user message, not a second tool result."""
from __future__ import annotations

import json
import threading
import uuid
from typing import Any, Callable


SPEC = {
    "type": "function",
    "name": "request_user_input",
    "description": (
        "Ask the person one to three questions. By default this returns immediately; continue independent work. "
        "Any reply arrives as a new user message with the request ID. Set wait to true if blocked: the tool then "
        "returns the answers instead. Options are suggestions; free text is always available. Silence is not consent."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "wait": {"type": "boolean", "description": "Wait for the answers instead of continuing. Default false."},
            "questions": {
                "type": "array", "minItems": 1, "maxItems": 3,
                "items": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": "The complete question."},
                        "options": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
                    },
                    "required": ["title"], "additionalProperties": False,
                },
            },
        },
        "required": ["questions"], "additionalProperties": False,
    },
}


def validate(args: dict[str, Any]) -> None:
    questions = args.get("questions")
    if set(args) - {"questions", "wait"} or not isinstance(args.get("wait", False), bool):
        raise ValueError("expected questions and an optional boolean wait")
    if not isinstance(questions, list) or not 1 <= len(questions) <= 3:
        raise ValueError("provide one to three questions")
    for q in questions:
        if not isinstance(q, dict) or set(q) - {"title", "options"}:
            raise ValueError("each question needs a title and optional options")
        options = q.get("options", [])
        if not isinstance(options, list) or len(options) > 6:
            raise ValueError("provide at most six options per question")
        for text in [q.get("title"), *options]:
            if not isinstance(text, str) or not text.strip() or len(text) > 500 or not text.isprintable():
                raise ValueError("use non-empty, single-line questions and options up to 500 characters each")


def receipt(result: str) -> tuple[str, str]:
    try:
        data = json.loads(result)
    except ValueError:
        return "", result
    if data.get("status") == "pending":
        return "Asked", "Sent to the conversation"
    if data.get("status") == "skipped":
        return "Skipped", "Skipped"
    return "Answered", "\n".join(f"{a['question']} → {a['answer']}" for a in data["answers"])


class Questions:
    spec = SPEC

    def __init__(self, lock: threading.RLock, changed: Callable[[], None], send: Callable[[str], Any]):
        self.lock = lock
        self.changed = changed
        self.send = send
        self.pending: dict[str, dict[str, Any]] = {}
        self.waiting: dict[str, Any] | None = None
        self.ready = threading.Event()

    def snapshot(self) -> list[dict[str, Any]]:
        with self.lock:
            return sorted(self.pending.values(), key=lambda q: not q["wait"])

    def __call__(self, args: dict[str, Any], check_cancel: Callable[[], None]) -> str:
        validate(args)
        key = uuid.uuid4().hex[:12]
        wait = args.get("wait", False)
        with self.lock:
            check_cancel()
            if wait:
                self.ready.clear()
                self.waiting = None
            self.pending[key] = {"id": key, "wait": wait, "questions": args["questions"]}
            self.changed()
        if not wait:
            return json.dumps({"status": "pending", "request_id": key})
        # Tools execute in order, so only one call can be blocked. Never hold the host lock while waiting.
        while not self.ready.wait(0.1):
            check_cancel()
        check_cancel()
        return json.dumps(self.waiting, ensure_ascii=False)

    def answer(self, key: str, answers: list[str] | None) -> None:
        with self.lock:
            request = self.pending.get(key)
            if not request:
                raise ValueError("This question is no longer pending.")
            questions = request["questions"]
            result: dict[str, Any] = {"status": "skipped" if answers is None else "answered", "request_id": key}
            if answers is not None:
                if (not isinstance(answers, list) or len(answers) != len(questions)
                        or not all(isinstance(a, str) and a.strip() for a in answers)):
                    raise ValueError("Answer each question before submitting.")
                result["answers"] = [{"question": q["title"], "answer": a.strip()} for q, a in zip(questions, answers)]
            del self.pending[key]
            if request["wait"]:
                self.waiting = result
                self.ready.set()
            else:
                lines = [f"Reply to {key}:"]
                if answers is None:
                    lines.append("Skipped.")
                for item in result.get("answers", []):
                    lines.extend([item["question"], item["answer"]])
                try:
                    self.send("\n".join(lines))
                except Exception:
                    self.pending[key] = request
                    raise
            self.changed()

    def clear(self) -> None:
        with self.lock:
            if self.pending:
                self.pending.clear()
                self.changed()
