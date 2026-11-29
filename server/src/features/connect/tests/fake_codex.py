#!/usr/bin/env python3
"""A stand-in for `codex exec --json` in tests: no network, model or login.

It reads the prompt from standard input and prints Codex's JSONL events (codex-rs/exec/src/exec_events.rs).
A prompt containing "write" makes it create codex-note.txt, but only when the sandbox allows writing,
as the real sandbox would. Each call is logged to $CODEX_HOME/calls.jsonl, and each thread gets a
rollout file under $CODEX_HOME/sessions, like the real one, so a later `resume` can be checked."""
import json
import os
from pathlib import Path
import sys
import uuid


def emit(event):
    print(json.dumps(event), flush=True)


def main():
    argv = sys.argv[1:]
    home = Path(os.environ["CODEX_HOME"])
    prompt = sys.stdin.read()
    sandbox = next((value.split("=", 1)[1].strip('"') for value in argv if value.startswith("sandbox_mode=")), "")
    resumed = argv[:2] == ["exec", "resume"]
    if resumed:
        thread_id = argv[-2]
        if not (home / "sessions" / f"rollout-{thread_id}.jsonl").is_file():
            print(f"Error: no rollout found for thread id {thread_id}", file=sys.stderr)
            return 1
    else:
        thread_id = str(uuid.uuid4())
        (home / "sessions").mkdir(parents=True, exist_ok=True)
        (home / "sessions" / f"rollout-{thread_id}.jsonl").write_text("{}\n")
    with (home / "calls.jsonl").open("a") as log:
        log.write(json.dumps({"argv": argv, "prompt": prompt, "cwd": os.getcwd(), "env": sorted(os.environ)}) + "\n")
    emit({"type": "thread.started", "thread_id": thread_id})
    emit({"type": "turn.started"})
    emit({"type": "error", "message": "Reconnecting... 1/5"})
    emit({"type": "item.started", "item": {"id": "item_1", "type": "command_execution", "command": "ls", "aggregated_output": "", "exit_code": None, "status": "in_progress"}})
    emit({"type": "item.completed", "item": {"id": "item_1", "type": "command_execution", "command": "ls", "aggregated_output": "brief.md\n", "exit_code": 0, "status": "completed"}})
    if "write" in prompt:
        if sandbox == "workspace-write":
            Path("codex-note.txt").write_text("from codex")
            emit({"type": "item.completed", "item": {"id": "item_2", "type": "file_change", "changes": [{"path": str(Path.cwd() / "codex-note.txt"), "kind": "add"}], "status": "completed"}})
        else:
            emit({"type": "item.completed", "item": {"id": "item_2", "type": "file_change", "changes": [{"path": "codex-note.txt", "kind": "add"}], "status": "failed"}})
    emit({"type": "item.completed", "item": {"id": "item_3", "type": "reasoning", "text": "thinking"}})
    last_line = prompt.strip().splitlines()[-1]
    answer = f"Codex saw: {last_line}"
    if resumed:
        answer += " (resumed)"
    emit({"type": "item.completed", "item": {"id": "item_4", "type": "agent_message", "text": answer}})
    emit({"type": "turn.completed", "usage": {"input_tokens": 50, "cached_input_tokens": 10, "output_tokens": 7, "reasoning_output_tokens": 0}})
    return 0


if __name__ == "__main__":
    sys.exit(main())
