#!/usr/bin/env python3
"""A stand-in `claude` that speaks the stream-json protocol, for the runner and route tests.

What it does is chosen by the user message: "hello" streams a short answer; "ask-write" asks the host
for permission to write note.txt and waits for the answer; "slow" streams a little then waits for an
interrupt; "stuck" ignores everything (and starts a child process); "/cost" prints a command-style
answer; "noresult" exits without answering; "flood" and "bigline" print too much. It records its
arguments and environment variable NAMES in seen.json in its working directory."""
import json
import os
import subprocess
import sys
import time

args = sys.argv[1:]
session = "00000000-0000-4000-8000-000000000000"
for flag in ("--session-id", "--resume"):
    if flag in args:
        session = args[args.index(flag) + 1]
with open("seen.json", "w", encoding="utf-8") as handle:
    json.dump({"argv": args, "env": sorted(os.environ), "cwd": os.getcwd()}, handle)


def out(obj):
    print(json.dumps(obj), flush=True)


def init():
    out({"type": "system", "subtype": "init", "session_id": session, "model": "fake-model", "permissionMode": "default",
         "tools": ["Read", "Write"]})
    out({"type": "system", "subtype": "commands_changed",
         "commands": [{"name": "cost", "description": "Show usage", "argumentHint": "", "builtin": True}]})


def result(**extra):
    out({"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "total_cost_usd": 0.01,
         "usage": {"input_tokens": 3, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 900, "output_tokens": 42},
         "stop_reason": "end_turn", "terminal_reason": "completed", "permission_denials": [], "result": "", **extra})


def stream_text(message_id, pieces):
    out({"type": "stream_event", "event": {"type": "message_start", "message": {"id": message_id}}})
    for piece in pieces:
        out({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": piece}}})
    out({"type": "assistant", "message": {"id": message_id, "model": "fake-model", "role": "assistant",
                                           "content": [{"type": "text", "text": "".join(pieces)}]}})


def next_message():
    """The next JSON object on stdin, or None at end of input."""
    while True:
        line = sys.stdin.readline()
        if not line:
            return None
        try:
            return json.loads(line)
        except ValueError:
            continue


def answer_initialize(message):
    out({"type": "control_response", "response": {"subtype": "success", "request_id": message["request_id"], "response": {
        "commands": [{"name": "cost", "description": "Show usage", "argumentHint": "", "builtin": True}],
        "models": [{"value": "default", "displayName": "Default"}], "current_permission_mode": "default",
        "account": {"email": "someone@example.com"}}}})


while True:
    message = next_message()
    if message is None:
        sys.exit(0)
    if message.get("type") == "control_request" and message["request"]["subtype"] == "initialize":
        answer_initialize(message)
        continue
    if message.get("type") == "user":
        break

text = message["message"]["content"]
if text == "noresult":
    # Fails before it ever starts a session, like a logged-out CLI.
    print("not logged in", file=sys.stderr)
    sys.exit(1)
init()
if text == "hello":
    stream_text("m1", ["Hel", "lo"])
    result(result="Hello")
elif text == "ask-write":
    out({"type": "assistant", "message": {"id": "m2", "role": "assistant", "content": [
        {"type": "tool_use", "id": "toolu_1", "name": "Write", "input": {"file_path": os.path.join(os.getcwd(), "note.txt"), "content": "hi"}}]}})
    out({"type": "control_request", "request_id": "req-1", "request": {
        "subtype": "can_use_tool", "tool_name": "Write", "input": {"file_path": os.path.join(os.getcwd(), "note.txt"), "content": "hi"},
        "tool_use_id": "toolu_1", "permission_suggestions": [{"type": "setMode", "mode": "acceptEdits", "destination": "session"}]}})
    reply = next_message()
    behavior = reply["response"]["response"]["behavior"]
    denied = []
    if behavior == "allow":
        with open("note.txt", "w", encoding="utf-8") as handle:
            handle.write(reply["response"]["response"]["updatedInput"]["content"])
        out({"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "File created", "is_error": False}]}})
    else:
        denied = [{"tool_name": "Write", "tool_use_id": "toolu_1", "tool_input": {}}]
        out({"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": reply["response"]["response"]["message"], "is_error": True}]}})
    stream_text("m3", ["Done: " + behavior])
    result(permission_denials=denied)
elif text == "slow":
    stream_text("m4", ["start"])
    while True:
        message = next_message()
        if message is None:
            sys.exit(0)
        if message.get("type") == "control_request" and message["request"]["subtype"] == "interrupt":
            out({"type": "control_response", "response": {"subtype": "success", "request_id": message["request_id"], "response": {"still_queued": []}}})
            out({"type": "result", "subtype": "error_during_execution", "is_error": True, "num_turns": 1, "terminal_reason": "aborted_streaming",
                 "permission_denials": [], "result": None})
            break
elif text == "stuck":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    with open("child.pid", "w", encoding="utf-8") as handle:
        handle.write(str(child.pid))
    stream_text("m5", ["still here"])
    time.sleep(120)
elif text == "/cost":
    out({"type": "assistant", "message": {"id": "synthetic-1", "model": "<synthetic>", "role": "assistant", "content": [{"type": "text", "text": "Usage: 42%"}]}})
    result(result="Usage: 42%", local_command="cost", num_turns=0)
elif text == "/clear":
    out({"type": "conversation_reset", "new_conversation_id": "11111111-1111-4111-8111-111111111111", "trigger": "clear"})
    result(local_command="clear", num_turns=0)
elif text == "flood":
    while True:
        out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "x" * 1000}}})
elif text == "bigline":
    out({"type": "assistant", "message": {"id": "big", "role": "assistant", "content": [{"type": "text", "text": "y" * 200_000}]}})
    time.sleep(120)
else:
    stream_text("m6", ["You said: " + text])
    result(result="You said: " + text)
