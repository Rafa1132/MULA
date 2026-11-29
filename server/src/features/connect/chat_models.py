"""Chat-only coding agents: a model answering from the chat's text, with no tools or files.

Shared by the OpenRouter agent (openrouter.py, on the server) and the Local agent (Ollama, run by
the Mula Connect helper on the sender's computer, scripts/mula_connect.py). Both speak the OpenAI
chat-completions format with streaming (server-sent events), so one reader serves both. Its events
use the Claude Code runner's shapes ("token", "result", "error"), so the chat page and Blocks need
nothing new.
"""
import asyncio
import json
from dataclasses import dataclass
from typing import Callable

import httpx

# What a reply's context may hold: the newest messages that fit.
MAX_HISTORY_MESSAGES = 40
MAX_HISTORY_CHARS = 60_000


def model_messages(history: list[dict], message: str, system_prompt: str) -> list[dict]:
    """The prompt: the system rules, then the newest earlier messages that fit, then this message.

    A teammate's message keeps its author's name, so the model can tell people apart. Replies that
    were interrupted before any text, and tool rows, carry no text and are left out."""
    kept = []
    used = len(message)
    for row in reversed(history):
        text = row.get("text") or ""
        if not text.strip() or row.get("role") not in ("user", "assistant"):
            continue
        if row["role"] == "user" and row.get("author"):
            text = f"{row['author']}: {text}"
        if len(kept) >= MAX_HISTORY_MESSAGES or used + len(text) > MAX_HISTORY_CHARS:
            break
        kept.append({"role": row["role"], "content": text})
        used += len(text)
    kept.reverse()
    return [{"role": "system", "content": system_prompt}, *kept, {"role": "user", "content": message}]


def parsed_chunk(line: str) -> dict | None:
    """One server-sent event line as JSON, or None for comments, keep-alives and the end marker."""
    if not line.startswith("data:"):
        return None
    data = line[len("data:"):].strip()
    if not data or data == "[DONE]":
        return None
    try:
        chunk = json.loads(data)
    except json.JSONDecodeError:
        return None
    if not isinstance(chunk, dict):
        return None
    return chunk


def chunk_text(chunk: dict) -> str:
    """The answer text in a chunk. A model's thinking (`reasoning`) is not part of the answer."""
    choices = chunk.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return ""
    delta = choices[0].get("delta")
    if not isinstance(delta, dict):
        return ""
    content = delta.get("content")
    if isinstance(content, str):
        return content
    return ""


def chunk_tokens(chunk: dict, tokens: dict) -> None:
    usage = chunk.get("usage")
    if not isinstance(usage, dict):
        return
    for name, field in (("input", "prompt_tokens"), ("output", "completion_tokens")):
        if isinstance(usage.get(field), int):
            tokens[name] = usage[field]


@dataclass
class Failures:
    """What the chat says when the model can't answer, in the words of the agent's own setting."""

    status: Callable[[int], str]
    midway: str
    timeout: str
    unreachable: str


async def stream_completion(client: httpx.AsyncClient, url: str, body: dict, headers: dict, stopping: asyncio.Event,
                            failures: Failures):
    """Streams one answer as runner events: tokens, then a result, or an error.

    A set `stopping` ends it quietly, keeping what was written; with no result, the saved reply is
    noted as interrupted."""
    tokens = {"input": 0, "output": 0}
    try:
        async with client.stream("POST", url, json=body, headers=headers) as response:
            if response.status_code != 200:
                yield {"type": "error", "detail": failures.status(response.status_code)}
                return
            async for line in response.aiter_lines():
                if stopping.is_set():
                    return
                chunk = parsed_chunk(line)
                if chunk is None:
                    continue
                if isinstance(chunk.get("error"), dict):
                    # An error after the stream started (the host failed mid-answer).
                    yield {"type": "error", "detail": failures.midway}
                    return
                text = chunk_text(chunk)
                if text:
                    yield {"type": "token", "content": text}
                chunk_tokens(chunk, tokens)
    except httpx.TimeoutException:
        yield {"type": "error", "detail": failures.timeout}
        return
    except httpx.HTTPError:
        yield {"type": "error", "detail": failures.unreachable}
        return
    yield {"type": "result", "turns": 1, "tokens": tokens, "denied_tools": []}
