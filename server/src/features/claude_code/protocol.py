"""The Claude Code stream-json protocol, in one pure module (no processes, no I/O).

Mula runs `claude -p --input-format stream-json --output-format stream-json` and talks to it with
one JSON object per line. The shapes here were captured from the real CLI (2.1.311) and are pinned
by the fixtures in tests/fixtures. The control messages (`can_use_tool`, `initialize`, `interrupt`)
are not documented as a public API, so everything that knows about them lives in this file: if a
future CLI changes them, this is the only module to update.

`Parser.feed(line)` turns one output line into zero or more *normalized events* for the chat UI.
Lines it doesn't know are ignored, never fatal, so a newer CLI that adds a message kind keeps
working. Output that reaches the UI is scrubbed of anything that looks like a secret."""

import json

from ..cli_adapters.safety import scrub

TOOL_RESULT_LIMIT = 4_000
INPUT_LIMIT = 2_000
SUMMARY_LIMIT = 160
DESCRIPTION_LIMIT = 240
TEXT_LIMIT = 40_000


# --- what Mula sends ---------------------------------------------------------------------------

def user_line(text: str) -> str:
    """One user turn. A message starting with "/" is a slash command to Claude Code, unchanged."""
    return json.dumps({"type": "user", "message": {"role": "user", "content": text},
                       "parent_tool_use_id": None, "session_id": ""}) + "\n"


def initialize_line(request_id: str) -> str:
    """Asks for the command list, models and permission mode. Needs no model call."""
    return json.dumps({"type": "control_request", "request_id": request_id,
                       "request": {"subtype": "initialize", "hooks": None}}) + "\n"


def interrupt_line(request_id: str) -> str:
    """Stops the current turn and keeps the session (the turn ends as `error_during_execution`)."""
    return json.dumps({"type": "control_request", "request_id": request_id, "request": {"subtype": "interrupt"}}) + "\n"


def permission_response_line(request_id: str, allow: bool, original_input: dict | None = None,
                             message: str = "The owner declined this action.") -> str:
    """The owner's answer to a `can_use_tool` request. Allow repeats the original input unchanged:
    Mula never edits what Claude asked to run."""
    if allow:
        body = {"behavior": "allow", "updatedInput": original_input or {}}
    else:
        body = {"behavior": "deny", "message": message, "interrupt": False}
    return json.dumps({"type": "control_response", "response": {"subtype": "success", "request_id": request_id, "response": body}}) + "\n"


def unsupported_request_line(request_id: str) -> str:
    """The answer to any control request Mula doesn't handle (hooks, MCP bridges): an error, so the
    CLI isn't left waiting."""
    return json.dumps({"type": "control_response", "response": {"subtype": "error", "request_id": request_id,
                                                                "error": "Not supported by this host."}}) + "\n"


# --- what the CLI prints -----------------------------------------------------------------------

def clip(text: str, limit: int) -> str:
    if len(text) > limit:
        return text[:limit] + " […]"
    return text


def describe_tool(name: str, tool_input) -> str:
    """One short line saying what a tool call does, for the collapsed activity row."""
    if not isinstance(tool_input, dict):
        return name
    for key in ("command", "file_path", "path", "pattern", "url", "query", "description"):
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            return clip(scrub(" ".join(value.split())), SUMMARY_LIMIT)
    return name


def input_preview(tool_input) -> str:
    """The tool input as readable JSON, shortened and scrubbed (for the permission card)."""
    try:
        text = json.dumps(tool_input, indent=2, ensure_ascii=False)
    except (TypeError, ValueError):
        return ""
    return clip(scrub(text), INPUT_LIMIT)


def command_entry(entry) -> dict | None:
    if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
        return None
    return {"name": entry["name"], "description": clip(" ".join(str(entry.get("description") or "").split()), DESCRIPTION_LIMIT),
            "argument_hint": str(entry.get("argumentHint") or ""), "builtin": entry.get("builtin") is True}


def command_list(entries) -> list[dict]:
    found = []
    if isinstance(entries, list):
        for entry in entries:
            normalized = command_entry(entry)
            if normalized is not None:
                found.append(normalized)
    return found


def initialize_info(response: dict) -> dict:
    """What the UI may know from the `initialize` answer: commands, models and the permission mode.
    The answer also carries the account's email and organization and local paths; none are copied."""
    models = []
    for entry in response.get("models") or []:
        if isinstance(entry, dict) and isinstance(entry.get("value"), str):
            # `resolved` is the real model id a choice runs (what the init message reports), so the
            # UI can show "Opus 5.5" instead of "claude-opus-5-5".
            models.append({"value": entry["value"], "name": str(entry.get("displayName") or entry["value"]),
                           "description": str(entry.get("description") or ""), "resolved": str(entry.get("resolvedModel") or "")})
    return {"commands": command_list(response.get("commands")), "models": models,
            "permission_mode": str(response.get("current_permission_mode") or "")}


def count(value) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return 0


def turn_tokens(usage) -> dict:
    """Tokens used by this one turn. `input` is everything sent to the model, including what came
    from the prompt cache, so it reflects the context Claude read; `output` is what it wrote. The
    result's `modelUsage` and cost are running totals for the whole session, so they are not used."""
    if not isinstance(usage, dict):
        return {"input": 0, "output": 0}
    sent = count(usage.get("input_tokens")) + count(usage.get("cache_creation_input_tokens")) + count(usage.get("cache_read_input_tokens"))
    return {"input": sent, "output": count(usage.get("output_tokens"))}


def text_blocks(content) -> list[str]:
    if not isinstance(content, list):
        return []
    return [block["text"] for block in content if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)]


def tool_result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text")
    return ""


class Parser:
    """Stateful because a few things span lines: which assistant messages were already streamed as
    text deltas (so their complete message isn't shown twice), and the replay that follows /compact."""

    def __init__(self):
        self.streamed_messages: set[str] = set()
        self.replaying = False

    def feed(self, line: str) -> list[dict]:
        try:
            message = json.loads(line)
        except ValueError:
            return []
        if not isinstance(message, dict):
            return []
        handler = getattr(self, "on_" + str(message.get("type")), None)
        if handler is None:
            return []
        return handler(message)

    def on_system(self, message: dict) -> list[dict]:
        subtype = message.get("subtype")
        if subtype == "init":
            return [{"type": "init", "session_id": str(message.get("session_id") or ""), "model": str(message.get("model") or ""),
                     "permission_mode": str(message.get("permissionMode") or ""), "tools": [str(tool) for tool in message.get("tools") or []]}]
        if subtype == "commands_changed":
            return [{"type": "commands", "commands": command_list(message.get("commands"))}]
        if subtype == "compact_boundary":
            # The CLI now re-sends earlier command outputs; they are not new, so hide them until the result.
            self.replaying = True
            metadata = message.get("compact_metadata") or {}
            return [{"type": "compact", "trigger": str(metadata.get("trigger") or ""),
                     "before": metadata.get("pre_tokens"), "after": metadata.get("post_tokens")}]
        return []

    def on_stream_event(self, message: dict) -> list[dict]:
        event = message.get("event")
        if not isinstance(event, dict):
            return []
        if event.get("type") == "message_start":
            identifier = (event.get("message") or {}).get("id")
            if isinstance(identifier, str):
                self.streamed_messages.add(identifier)
            return []
        if event.get("type") == "content_block_delta":
            delta = event.get("delta")
            if isinstance(delta, dict) and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                return [{"type": "token", "content": scrub(delta["text"])}]
        return []

    def on_assistant(self, message: dict) -> list[dict]:
        if self.replaying:
            return []
        body = message.get("message")
        if not isinstance(body, dict):
            return []
        events = []
        content = body.get("content")
        if body.get("id") not in self.streamed_messages:
            # Slash command output (/cost, /context) arrives only as a whole message, never as deltas.
            for text in text_blocks(content):
                events.append({"type": "token", "content": scrub(clip(text, TEXT_LIMIT))})
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    events.append({"type": "tool_use", "id": str(block.get("id") or ""), "name": str(block.get("name") or ""),
                                   "summary": describe_tool(str(block.get("name") or ""), block.get("input")),
                                   "input": input_preview(block.get("input"))})
        return events

    def on_user(self, message: dict) -> list[dict]:
        body = message.get("message")
        content = None
        if isinstance(body, dict):
            content = body.get("content")
        if not isinstance(content, list):
            return []
        events = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                events.append({"type": "tool_result", "tool_use_id": str(block.get("tool_use_id") or ""),
                               "is_error": block.get("is_error") is True,
                               "content": clip(scrub(tool_result_text(block.get("content"))), TOOL_RESULT_LIMIT)})
        return events

    def on_control_request(self, message: dict) -> list[dict]:
        request = message.get("request")
        request_id = message.get("request_id")
        if not isinstance(request, dict) or not isinstance(request_id, str):
            return []
        if request.get("subtype") != "can_use_tool":
            return [{"type": "unsupported_request", "request_id": request_id, "subtype": str(request.get("subtype"))}]
        tool_input = request.get("input")
        if not isinstance(tool_input, dict):
            tool_input = {}
        return [{"type": "permission_request", "request_id": request_id, "tool": str(request.get("tool_name") or ""),
                 "summary": describe_tool(str(request.get("tool_name") or ""), tool_input),
                 "input": input_preview(tool_input), "raw_input": tool_input,
                 "tool_use_id": str(request.get("tool_use_id") or ""),
                 "suggests_accept_edits": any(isinstance(item, dict) and item.get("mode") == "acceptEdits"
                                              for item in request.get("permission_suggestions") or [])}]

    def on_control_response(self, message: dict) -> list[dict]:
        response = message.get("response")
        if not isinstance(response, dict):
            return []
        payload = response.get("response")
        if not isinstance(payload, dict):
            payload = {}
        return [{"type": "control_response", "request_id": str(response.get("request_id") or ""),
                 "ok": response.get("subtype") == "success", "payload": payload}]

    def on_conversation_reset(self, message: dict) -> list[dict]:
        return [{"type": "reset", "conversation_id": str(message.get("new_conversation_id") or "")}]

    def on_result(self, message: dict) -> list[dict]:
        self.replaying = False
        denied = []
        for entry in message.get("permission_denials") or []:
            if isinstance(entry, dict) and isinstance(entry.get("tool_name"), str):
                denied.append(entry["tool_name"])
        text = message.get("result")
        if not isinstance(text, str):
            text = ""
        return [{"type": "result", "subtype": str(message.get("subtype") or ""), "is_error": message.get("is_error") is True,
                 "turns": message.get("num_turns"), "tokens": turn_tokens(message.get("usage")),
                 "stop_reason": message.get("stop_reason"), "terminal_reason": message.get("terminal_reason"),
                 "local_command": message.get("local_command"), "denied_tools": denied,
                 "text": scrub(clip(text, TEXT_LIMIT))}]
