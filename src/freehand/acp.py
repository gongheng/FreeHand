"""The Agent Client Protocol over stdio: `freehand acp` lets an editor like Zed drive Freehand as its agent.

ACP (https://agentclientprotocol.org) is newline-delimited JSON-RPC 2.0 on stdin and stdout. stdout carries the
protocol and nothing else, so this mode logs to stderr and the session's harness log only. A session here is a
Freehand session directory like the ones the terminal and the web interface make, under the same trust rules: an
editor's workspace the person has not trusted keeps its AGENTS.md and skills out of the context.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
import sys
import threading
from pathlib import Path
from typing import Any

from . import hooks, session, usercommands
from .runtime.agent import Agent, Cancelled, image_part

PROTOCOL_VERSION = 1
TOOL_KINDS = {"bash": "execute"}    # ACP kinds an editor shows next to a call; bash is Freehand's only tool
# session/update field names are the ACP v1 schema's (agentclientprotocol/agent-client-protocol, schema/v1)
STREAM_UPDATES = {"response.output_text.delta": "agent_message_chunk",
                  "response.reasoning_summary_text.delta": "agent_thought_chunk"}
EXIT = re.compile(r"\[exit (\d+)")  # tool_bash ends a normal result with this; other shapes did not run or failed
BUSY = -32002                       # JSON-RPC server-defined range; ACP leaves these codes to the agent


class AcpError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class Connection:
    """One ACP agent process: reads requests, drives Freehand sessions, streams what happens back as updates."""

    def __init__(self, inp: Any = None, out: Any = None, new_session: Any = None) -> None:
        # streams are injectable so tests can drive the protocol without a real stdio
        self.inp = inp if inp is not None else sys.stdin
        self.out = out if out is not None else sys.stdout
        self.new_session = new_session or (lambda cwd: session.create(cwd, interactive=True))
        self._write_lock = threading.Lock()
        self._agents: dict[str, Agent] = {}       # sessionId -> the agent behind it
        self._turns: list[threading.Thread] = []  # running session/prompt handlers, joined at shutdown
        self._active: dict[str, dict[str, str]] = {}   # sessionId -> tool name -> the call id it runs under
        self._calls: dict[str, int] = {}          # sessionId -> the last tool call number given out
        self._busy: set[str] = set()              # sessions with a turn in flight; meta["status"] starts "running"

    # ---- protocol ------------------------------------------------------------------------------------------------ #
    def run(self) -> int:
        """Serve requests until stdin closes, then stop any turn still running."""
        for raw in self.inp:
            raw = raw.strip()
            if not raw:
                continue
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                self._failure(None, -32700, "that line was not JSON")
                continue
            self._dispatch(message)
        self.shutdown()
        return 0

    def _dispatch(self, message: Any) -> None:
        if not isinstance(message, dict):
            self._failure(None, -32600, "a message must be a JSON-RPC object")
            return
        method, id, params = message.get("method"), message.get("id"), message.get("params") or {}
        if id is None:                               # a notification: nothing to answer
            if method == "session/cancel":
                self._cancel(params.get("sessionId"))
            return
        if method == "session/prompt":
            # a turn can run for minutes; keep reading so the editor's session/cancel reaches the running turn
            thread = threading.Thread(target=self._prompt, args=(id, params), daemon=True,
                                      name=f"acp-{params.get('sessionId')}")
            self._turns.append(thread)
            thread.start()
            return
        try:
            self._result(id, self._request(str(method), params))
        except AcpError as exc:
            self._failure(id, exc.code, exc.message)
        except Exception as exc:  # noqa: BLE001  (a bug in one handler must not kill the agent process)
            self._failure(id, -32603, f"{exc.__class__.__name__}: {exc}")

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            return {"protocolVersion": PROTOCOL_VERSION, "agentCapabilities": {"loadSession": False},
                    "authMethods": []}
        if method == "session/new":
            return self._session_new(params)
        raise AcpError(-32601, f"this agent does not speak {method}")

    def _session_new(self, params: dict[str, Any]) -> dict[str, Any]:
        cwd = params.get("cwd")
        d = self.new_session(Path(cwd) if cwd else None)
        agent = Agent(d)
        agent.log_to_stderr = False                  # stdout is the protocol
        agent.login_hint = "`freehand login` in a terminal"
        agent.start()
        hooks.attach(agent, d, Path(agent.cfg.get("workdir") or "."))
        agent.observer = self._observe(d.name)
        self._agents[d.name] = agent
        self._commands(d.name, agent)                # the editor shows these as it likes, right away
        return {"sessionId": d.name}

    def _prompt(self, id: Any, params: dict[str, Any]) -> None:
        sid = params.get("sessionId")
        try:
            agent = self._agents.get(sid)
            if agent is None:
                raise AcpError(-32602, f"no such session: {sid}")
            if sid in self._busy:
                raise AcpError(BUSY, f"session {sid} is still working; cancel it first")
            self._busy.add(sid)
            text, images = self._prompt_parts(params.get("prompt") or [])
            trusted = agent.cfg.get("project_instructions", True) is not False
            expanded = usercommands.expand(Path(agent.cfg.get("workdir") or "."), text, project=trusted,
                                           taken=tuple(usercommands.BUILTIN))
            problem = session.credentials_problem(agent.cfg)
            if problem:
                raise AcpError(-32000, f"{problem}\n({agent.login_hint} sets it up)")
            status, summary = agent.submit(expanded or text, images=images)
        except Cancelled:
            self._interrupted(sid)
            self._result(id, {"stopReason": "cancelled"})
            return
        except AcpError as exc:
            self._failure(id, exc.code, exc.message)
            return
        except Exception as exc:  # noqa: BLE001
            self._failure(id, -32603, f"{exc.__class__.__name__}: {exc}")
            return
        finally:
            self._busy.discard(sid)
        if status in ("replied", "done"):
            self._result(id, {"stopReason": "end_turn"})
        elif status == "interrupted":
            self._result(id, {"stopReason": "cancelled"})
        else:
            self._failure(id, -32000, str(summary or status))

    def _cancel(self, sid: str | None) -> None:
        """The editor stopped waiting: cut the model response and kill the running command (agent.cancel is
        thread-safe; the turn's thread turns the cut into a cancelled answer)."""
        agent = self._agents.get(sid or "")
        if agent is not None:
            agent.cancel()

    def _interrupted(self, sid: str | None) -> None:
        agent = self._agents.get(sid or "")
        if agent is not None:
            agent.interrupted()

    def shutdown(self) -> None:
        for sid in self._busy:                       # stdin closed mid-turn: cut it so no command outlives us
            agent = self._agents.get(sid)
            if agent is not None:
                agent.cancel()
        for thread in self._turns:
            thread.join(5)                           # let the turn save its transcript before the process exits

    # ---- content blocks ------------------------------------------------------------------------------------------ #
    def _prompt_parts(self, blocks: Any) -> tuple[str, list[dict[str, Any]]]:
        """ACP prompt blocks as Freehand takes them: the text to send and image parts to sit next to it."""
        text: list[str] = []
        images: list[dict[str, Any]] = []
        for block in blocks or []:
            kind = block.get("type")
            if kind == "text":
                text.append(str(block.get("text") or ""))
            elif kind == "image":
                part = self._image_part(block)
                if part is not None:
                    images.append(part)
                else:
                    text.append("[an image in the message could not be read]")
            elif kind == "resource_link":
                text.append(f"{block.get('name') or 'link'}: {block.get('uri')}")
            elif kind == "resource":
                data = (block.get("resource") or {})
                text.append(str(data.get("text")) if data.get("text") is not None
                            else f"[{data.get('uri') or 'a resource'} is binary; read it with bash if needed]")
            elif kind == "audio":
                text.append("[audio in the message is not supported]")
        text = [part for part in text if part]
        if not text and not images:
            raise AcpError(-32602, "the prompt is empty")
        return "\n".join(text), images

    @staticmethod
    def _image_part(block: dict[str, Any]) -> dict[str, Any] | None:
        data = block.get("data")
        if not isinstance(data, str) or not data:
            return None
        try:
            raw = base64.b64decode(data, validate=True)
        except (ValueError, binascii.Error):
            return None
        return image_part(raw)                       # None when the bytes are not png/jpeg/gif/webp

    # ---- what the agent does, as session/update ------------------------------------------------------------------ #
    def _observe(self, sid: str):
        def observe(kind: str, data: dict[str, Any]) -> None:
            if kind == "stream":
                update = STREAM_UPDATES.get(data.get("event"))
                if update:
                    # the chunk's field is `content` in v1 (it was `contentBlock` in the 2025 pre-1.0 schema)
                    self._update(sid, {"sessionUpdate": update,
                                       "content": {"type": "text",
                                                   "text": data.get("data", {}).get("delta", "")}})
            elif kind == "tool_start":
                self._calls[sid] = self._calls.get(sid, 0) + 1
                call_id = f"call_{self._calls[sid]}"
                self._active.setdefault(sid, {})[data["name"]] = call_id
                args = data.get("args") or {}
                self._update(sid, {"sessionUpdate": "tool_call", "toolCallId": call_id, "name": data["name"],
                                   "title": self._title(data["name"], args),
                                   "kind": TOOL_KINDS.get(data["name"], "other"), "status": "in_progress",
                                   "rawInput": args})
            elif kind == "tool_end":
                call_id = self._active.get(sid, {}).pop(data["name"], None)
                if call_id is None:                  # a tool_end without a start (a replayed display) shows nothing
                    return
                result = str(data.get("result") or "")
                self._update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": call_id,
                                   "status": self._outcome(data["name"], result),
                                   "content": [{"type": "content", "content": {"type": "text", "text": result}}],
                                   "rawOutput": {"output": result}})
        return observe

    @staticmethod
    def _title(name: str, args: dict[str, Any]) -> str:
        if name == "bash":
            return str(args.get("command") or "bash")
        return name

    @staticmethod
    def _outcome(name: str, result: str) -> str:
        # a result that never ran (bad arguments, a blocking hook) and a non-zero exit are what failed means here
        if name in TOOL_KINDS and result.startswith(f"{name}: "):
            return "failed"
        exit = EXIT.search(result)
        return "completed" if exit is None else ("completed" if int(exit.group(1)) == 0 else "failed")

    def _commands(self, sid: str, agent: Agent) -> None:
        """The project's skills and commands, once at session start; the builtins stay out of an editor's menu."""
        trusted = agent.cfg.get("project_instructions", True) is not False
        cwd = Path(agent.cfg.get("workdir") or ".")
        found = usercommands.available(cwd, trusted, taken=tuple(usercommands.BUILTIN))
        self._update(sid, {"sessionUpdate": "available_commands_update",
                           "availableCommands": [{"name": c["name"], "description": c.get("description", "")}
                                                 for c in found]})

    # ---- wire ------------------------------------------------------------------------------------------------------ #
    def _update(self, sid: str, update: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": "session/update",
                    "params": {"sessionId": sid, "update": update}})

    def _result(self, id: Any, result: Any) -> None:
        self._send({"jsonrpc": "2.0", "id": id, "result": result})

    def _failure(self, id: Any, code: int, message: str) -> None:
        self._send({"jsonrpc": "2.0", "id": id, "error": {"code": code, "message": message}})

    def _send(self, message: dict[str, Any]) -> None:
        with self._write_lock:                       # turns answer from their own thread; keep the lines whole
            self.out.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.out.flush()


def main() -> int:
    return Connection().run()
