"""Turns a CLI's raw standard output into (a) readable live lines and (b) the final message.

Two parsers exist because only Claude Code is verified to print structured output. Everything else
is plain text. Parsers never raise on odd input: a CLI that changes its format must degrade to
"show the raw text", not break the run."""

import json

FINAL_MESSAGE_LIMIT = 20_000


def load_object(line: str) -> dict | None:
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        value = json.loads(line)
    except ValueError:
        return None
    if isinstance(value, dict):
        return value
    return None


def assistant_text(message: dict) -> str:
    """The text blocks of one assistant message, plus a marker for each tool the CLI used."""
    content = (message.get("message") or {}).get("content")
    if not isinstance(content, list):
        return ""
    parts = []
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            parts.append(block["text"])
        elif block.get("type") == "tool_use":
            parts.append(f"[tool: {block.get('name', 'unknown')}]")
    return "\n".join(parts)


def claude_display(line: str) -> str | None:
    """What the live panel shows for one raw stream-json line. None hides the line."""
    message = load_object(line)
    if message is None:
        return line
    if message.get("type") == "assistant":
        text = assistant_text(message)
        if text:
            return text
    return None


def claude_final_message(lines: list[str]) -> str:
    """The `result` object's text; if the CLI was stopped before one, the last assistant text."""
    last_assistant = ""
    for line in lines:
        message = load_object(line)
        if message is None:
            continue
        if message.get("type") == "result" and isinstance(message.get("result"), str):
            return message["result"][:FINAL_MESSAGE_LIMIT]
        if message.get("type") == "assistant":
            text = assistant_text(message)
            if text:
                last_assistant = text
    return last_assistant[:FINAL_MESSAGE_LIMIT]


def chat_delta(line: str) -> str | None:
    """The text of one streamed chunk (`--include-partial-messages`), or None for every other line.
    Whole assistant messages are not shown here: they repeat what the chunks already said."""
    message = load_object(line)
    if message is None or message.get("type") != "stream_event":
        return None
    event = message.get("event")
    if not isinstance(event, dict) or event.get("type") != "content_block_delta":
        return None
    delta = event.get("delta")
    if isinstance(delta, dict) and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
        return delta["text"]
    return None


def plain_display(line: str) -> str | None:
    return line


def plain_final_message(lines: list[str]) -> str:
    return "\n".join(lines).strip()[-FINAL_MESSAGE_LIMIT:]


PARSERS = {
    "claude-stream-json": (claude_display, claude_final_message),
    # Chat shows only the streamed chunks as they arrive; the final message is the `result`.
    "claude-chat-stream": (chat_delta, claude_final_message),
    "plain-text": (plain_display, plain_final_message),
}
