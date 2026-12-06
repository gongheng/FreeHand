"""The Agent Client Protocol over stdio: `freehand acp` lets an editor like Zed drive Freehand as its agent.

ACP (https://agentclientprotocol.org) is newline-delimited JSON-RPC 2.0 on stdin and stdout. stdout carries the
protocol and nothing else, so this mode logs to stderr and the session's harness log only. A session here is a
Freehand session directory like the ones the terminal and the web interface make, under the same trust rules: an
editor's workspace the person has not trusted keeps its AGENTS.md and skills out of the context. A session can be
resumed (`session/load` replays its journal) and the editor picks the model (`session/set_config_option`).
"""
from __future__ import annotations

import base64
import binascii
import json
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import export, hooks, session, usercommands
from .runtime.agent import Agent, Cancelled, image_part

PROTOCOL_VERSION = 1
TOOL_KINDS = {"bash": "execute"}    # ACP kinds an editor shows next to a call; bash is Freehand's only tool
# session/update field names are the ACP v1 schema's (agentclientprotocol/agent-client-protocol, schema/v1)
STREAM_UPDATES = {"response.output_text.delta": "agent_message_chunk",
                  "response.reasoning_summary_text.delta": "agent_thought_chunk"}
EXIT = re.compile(r"\[exit (\d+)")  # tool_bash ends a normal result with this; other shapes did not run or failed
NOT_FOUND = -32002                  # ACP's SessionNotFoundError; the data names the sessionId the editor asked for
BUSY = -32003                       # server-defined range; -32002 belongs to session-not-found, so busy moves aside
LIST_PAGE = 50                      # session/list answers at most this many; the editor walks on with nextCursor
OUTPUT_REPLAY_CHARS = 4000          # a replay is for reading; the full output stays one bash call away


class AcpError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


def model_options(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """The editor's model picker (an ACP config option): the connection's saved list, discovered on the first ask.
    Empty when the service offers nothing (no key, a fault): the editor hides the picker, and the CLI still works."""
    try:
        from . import ui                        # lazily: `freehand acp` starts quick and runs without rich
        known = ui.offered_models(cfg)
    except Exception:  # noqa: BLE001  (an empty picker must not fail the session)
        known = []
    current = str(cfg.get("model") or "")
    names = list(dict.fromkeys(([current] if current else []) + known))
    return [{"id": "model", "name": "Model", "category": "model", "currentValue": current,
             "options": [{"value": n, "name": n} for n in names]}] if names else []


def _journal(h: Path) -> list[dict[str, Any]]:
    """The session's journal events, oldest first; a session without a journal (never ran a turn) reads as none."""
    try:
        lines = (h / "log" / "journal.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    found: list[dict[str, Any]] = []
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue                            # a torn last line of a running session replays as what is there
        if isinstance(event, dict):
            found.append(event)
    return found


def _output_text(path: Any) -> str:
    """A command's output as the journal points at it: the file's text without the echoed command line, cut for
    reading."""
    try:
        text = Path(str(path)).read_text(encoding="utf-8", errors="replace").split("\n", 1)[-1]
    except OSError:
        return "[the output is gone]"
    return text[:OUTPUT_REPLAY_CHARS]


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
            self._failure(id, exc.code, exc.message, exc.data)
        except Exception as exc:  # noqa: BLE001  (a bug in one handler must not kill the agent process)
            self._failure(id, -32603, f"{exc.__class__.__name__}: {exc}")

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            return {"protocolVersion": PROTOCOL_VERSION, "agentCapabilities": {"loadSession": True},
                    "authMethods": []}
        if method == "session/new":
            return self._session_new(params)
        if method == "session/set_config_option":
            return self._set_config_option(params)
        if method == "session/load":
            return self._load(params)
        if method == "session/list":
            return self._list(params)
        raise AcpError(-32601, f"this agent does not speak {method}")

    def _session_new(self, params: dict[str, Any]) -> dict[str, Any]:
        cwd = params.get("cwd")
        d = self.new_session(Path(cwd) if cwd else None)
        agent = self._open(d)
        return {"sessionId": d.name, "configOptions": model_options(agent.cfg)}

    def _open(self, d: Path) -> Agent:
        """A Freehand agent behind a session directory, wired so what it does reaches the editor as updates."""
        agent = Agent(d)
        agent.log_to_stderr = False                  # stdout is the protocol
        agent.login_hint = "`freehand login` in a terminal"
        agent.start()
        hooks.attach(agent, d, Path(agent.cfg.get("workdir") or "."))
        agent.observer = self._observe(d.name)
        self._agents[d.name] = agent
        self._commands(d.name, agent)                # the editor shows these as it likes, right away
        return agent

    def _set_config_option(self, params: dict[str, Any]) -> dict[str, Any]:
        """The editor picked from a config option; only the model is offered, and the switch follows /model's path:
        the same API, or a transcript-converting move across APIs of one gateway."""
        sid, model = str(params.get("sessionId") or ""), params.get("value")
        agent = self._agents.get(sid)
        if agent is None:
            raise AcpError(-32602, f"no such session: {sid}")
        if params.get("configId") != "model":
            raise AcpError(-32602, f"this agent does not offer {params.get('configId')!r}")
        if not isinstance(model, str) or not model.strip():
            raise AcpError(-32602, "the model option takes a model name")
        if sid in self._busy:
            raise AcpError(BUSY, f"session {sid} is still working; cancel it first")
        changes: dict[str, Any] = {"model": model}
        gw = agent.cfg.get("gateway")
        route = session.gateway_route(model, gw) if gw else None
        if route and route["provider"] != agent.provider.name:
            try:
                agent.switch_api(model, **route)
            except ValueError as exc:                # e.g. GPT -> Claude: a transcript the other API cannot take
                raise AcpError(-32000, str(exc)) from None
            changes.update(route)
        changes.update(session.model_changes(agent.cfg, model))
        cfg_path = agent.h / "config.json"           # on disk too: the web interface and `freehand sessions` read it
        try:
            disk = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            disk = {}
        disk.update(changes)
        session._atomic_write_json(cfg_path, disk)
        agent.cfg.update(changes)
        session.save_session_setting(agent.cfg, "model", model)
        return {"configOptions": model_options(agent.cfg)}

    def _load(self, params: dict[str, Any]) -> dict[str, Any]:
        """Resume a session the editor knows (ACP session/load): the agent carries on in the same directory, and the
        conversation so far is replayed as updates for history the editor has never seen. The session keeps its own
        folder, API and trust; the request's cwd is informational."""
        sid = str(params.get("sessionId") or "")
        if not sid or Path(sid).name != sid:         # an editor-chosen id is a directory name, never a path
            raise AcpError(-32602, f"not a session id: {sid!r}")
        d = session.sessions_dir() / sid
        if not (d / "session.json").exists():
            raise AcpError(NOT_FOUND, f"no such session: {sid}", data={"sessionId": sid})
        agent = self._agents.get(sid)
        if agent is None:                            # already open here: nothing left to replay
            agent = self._open(d)
            self._replay(sid, agent)
        return {"sessionId": sid, "configOptions": model_options(agent.cfg)}

    def _replay(self, sid: str, agent: Agent) -> None:
        """The journal as updates: what the person sent, what the model thought and answered, and every tool call
        with how it ended. What no event recorded (streamed reasoning in full, stripped images) cannot come back."""
        open_calls: dict[str, str] = {}              # tool name -> the call id still without its outcome

        def close(name: str, result: str, failed: bool) -> None:
            call_id = open_calls.pop(name, None)
            if call_id is not None:
                self._update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": call_id,
                                   "status": "failed" if failed else "completed",
                                   "content": [{"type": "content", "content": {"type": "text", "text": result}}]})

        for event in _journal(agent.h):
            kind = event.get("kind")
            if kind == "user" and not event.get("context_only"):
                text = export.user_text(str(event.get("text") or ""))
                if event.get("images"):
                    text = (text + "\n" if text else "") + f"[{event['images']} image(s) not replayed]"
                if text:
                    self._update(sid, {"sessionUpdate": "user_message_chunk",
                                       "content": {"type": "text", "text": text}})
            elif kind == "reasoning" and event.get("text"):
                self._update(sid, {"sessionUpdate": "agent_thought_chunk",
                                   "content": {"type": "text", "text": str(event["text"])}})
            elif kind == "assistant" and event.get("text"):
                self._update(sid, {"sessionUpdate": "agent_message_chunk",
                                   "content": {"type": "text", "text": str(event["text"])}})
            elif kind == "tool_call":
                name = str(event.get("tool"))
                self._calls[sid] = self._calls.get(sid, 0) + 1
                open_calls[name] = f"call_{self._calls[sid]}"
                try:
                    args = json.loads(str(event.get("args") or "{}"))
                except ValueError:
                    args = {}
                self._update(sid, {"sessionUpdate": "tool_call", "toolCallId": open_calls[name], "name": name,
                                   "title": self._title(name, args),
                                   "kind": TOOL_KINDS.get(name, "other"), "status": "in_progress", "rawInput": args})
            elif kind == "tool_result":
                failed = bool(event.get("killed")) or int(event.get("exit_code") or 0) != 0
                close(str(event.get("tool")), _output_text(event.get("output")), failed)
            elif kind == "interrupt":
                for name in list(open_calls):
                    close(name, "[interrupted by the user before this finished]", True)
        for name in list(open_calls):                # a call that never came back (a crash, a torn journal line)
            close(name, "[no result was recorded]", True)

    def _list(self, params: dict[str, Any]) -> dict[str, Any]:
        """The sessions the person could go back to (ACP session/list): Freehand's own, newest first, one page at a
        time; the editor brings one back by loading it."""
        cursor = params.get("cursor")
        start = int(cursor) if isinstance(cursor, str) and cursor.isdigit() else 0
        every = session.all_sessions()
        found = [self._session_info(s) for s in every[start:start + LIST_PAGE]]
        answer: dict[str, Any] = {"sessions": found}
        if start + LIST_PAGE < len(every):
            answer["nextCursor"] = str(start + LIST_PAGE)
        return answer

    @staticmethod
    def _session_info(s: dict[str, Any]) -> dict[str, Any]:
        updated = datetime.fromtimestamp(s.get("asked") or 0, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"sessionId": s["id"], "cwd": s.get("cwd") or "", "title": s.get("title") or s["id"],
                "updatedAt": updated}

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

    def _failure(self, id: Any, code: int, message: str, data: Any = None) -> None:
        error: dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        self._send({"jsonrpc": "2.0", "id": id, "error": error})

    def _send(self, message: dict[str, Any]) -> None:
        with self._write_lock:                       # turns answer from their own thread; keep the lines whole
            self.out.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.out.flush()


def main() -> int:
    return Connection().run()
