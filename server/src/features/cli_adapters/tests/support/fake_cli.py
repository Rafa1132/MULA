#!/usr/bin/env python3
"""A stand-in CLI for the adapter tests. It never touches the network or a model.

The first argument picks a behaviour; "exit=N" anywhere in the arguments sets the exit code. The
tests put these arguments in the backend config, because the child's environment is minimal on
purpose and cannot carry them."""

import json
import os
import subprocess
import sys
import time

arguments = sys.argv[1:]
mode = "echo"
if arguments:
    mode = arguments[0]
exit_code = 0
for argument in arguments:
    if argument.startswith("exit="):
        exit_code = int(argument.removeprefix("exit="))

if mode == "echo":
    # Report exactly what arrived: every argument, standard input, and the working directory.
    stdin_text = ""
    if "stdin" in arguments:
        stdin_text = sys.stdin.read()
    print(json.dumps({"argv": arguments, "stdin": stdin_text, "cwd": os.getcwd()}), flush=True)
    sys.exit(exit_code)

if mode == "env":
    print(json.dumps(dict(os.environ)), flush=True)
    sys.exit(exit_code)

if mode == "tree":
    # A child that would outlive its parent unless the whole tree is killed.
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    with open("child.pid", "w", encoding="utf-8") as handle:
        handle.write(str(child.pid))
    print("ready", flush=True)
    time.sleep(120)
    sys.exit(exit_code)

if mode == "sleep":
    print("ready", flush=True)
    time.sleep(120)
    sys.exit(exit_code)

if mode == "flood":
    while True:
        sys.stdout.write("x" * 1000 + "\n")
        sys.stdout.flush()

if mode == "secret":
    print("the key is sk-abcdefghijklmnopqrstuvwxyz0123 and Bearer abcdefghijklmnop1234", flush=True)
    sys.exit(exit_code)

if mode == "artifact":
    with open("notes.txt", "w", encoding="utf-8") as handle:
        handle.write("written by the run")
    print("done", flush=True)
    sys.exit(exit_code)

if mode == "claude":
    print(json.dumps({"type": "system", "subtype": "init"}), flush=True)
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "thinking aloud"}]}}), flush=True)
    print(json.dumps({"type": "result", "result": "the final answer", "is_error": False}), flush=True)
    sys.exit(exit_code)

if mode == "auth":
    print(json.dumps({"loggedIn": "logged-out" not in arguments}), flush=True)
    sys.exit(exit_code)

sys.exit(2)
