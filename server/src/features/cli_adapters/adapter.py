"""The interface the rest of Mula uses to run a CLI, and the one engine behind it.

    start(task, workdir, options) -> run_id
    stream(run_id)                -> events: stdout/stderr lines and status changes
    cancel(run_id)
    result(run_id)                -> {exitCode, finalMessage, artifacts[]}

Callers get an adapter from `registry.get_adapter(name)` and never import a specific CLI. The
engine launches the CLI with an argument list (never a shell string), inside runs/<run_id>/, with a
fresh minimal environment, in its own process group so a cancel, timeout or output overrun kills the
whole tree. Task text is untrusted: it goes to the CLI's standard input, or as one argument after
`--`, so it can never become a flag or a command."""

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import shutil
import signal
import tempfile
from typing import AsyncIterator
from uuid import uuid4

from .backends import Backend
from .parsers import PARSERS
from .safety import (AdapterError, WriteApproval, build_environment, check_workspace, check_write_dirs,
                     is_disabled, run_folder, scrub, summarize_task)

logger = logging.getLogger(__name__)

MAX_TASK_CHARS = 20_000
MAX_LINE_BYTES = 8_192
MAX_ARTIFACTS = 100
TERMINATE_GRACE_SECONDS = 2.0
STATUS_TIMEOUT_SECONDS = 10
# How many finished runs stay in memory. Their folders stay on disk regardless.
KEEP_FINISHED_RUNS = 200
RECORD_FILE = "run.json"
OUTPUT_FILE = "output.log"
# Files the engine itself writes; everything else in the run folder is reported as an artifact.
ENGINE_FILES = {RECORD_FILE, OUTPUT_FILE}


@dataclass
class RunOptions:
    """What the caller may ask for. Everything is read-only unless `write` AND `approval` are set."""

    write: bool = False
    approval: WriteApproval | None = None
    # Extra folders an approved write run may touch, besides its own run folder.
    write_dirs: list[str] = field(default_factory=list)
    # Callers may only lower the backend's limits, never raise them.
    timeout_seconds: float | None = None
    max_output_bytes: int | None = None


@dataclass
class Run:
    run_id: str
    backend: str
    workspace: Path
    folder: Path
    write: bool
    approval: WriteApproval | None
    task_summary: str
    timeout_seconds: float
    max_output_bytes: int
    started_at: str
    ended_at: str | None = None
    status: str = "starting"
    stop_reason: str | None = None
    exit_code: int | None = None
    final_message: str = ""
    artifacts: list[str] = field(default_factory=list)
    done: bool = False
    bytes_seen: int = 0
    events: list[dict] = field(default_factory=list)
    stdout_lines: list[str] = field(default_factory=list)
    process: asyncio.subprocess.Process | None = None
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    worker: asyncio.Task | None = None


# Live and recently finished runs, shared by every adapter so any run id works with its adapter.
RUNS: dict[str, Run] = {}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def prune_finished_runs() -> None:
    finished = [run_id for run_id, run in RUNS.items() if run.done]
    for run_id in finished[:-KEEP_FINISHED_RUNS]:
        del RUNS[run_id]


def write_record(run: Run) -> None:
    """runs/<id>/run.json: backend, short task summary, times, exit code, approval. No secrets, no
    environment, no file contents."""
    approval = None
    if run.approval is not None:
        approval = {"approved_by": run.approval.approved_by, "approved_at": run.approval.approved_at}
    record = {
        "run_id": run.run_id, "backend": run.backend, "task_summary": run.task_summary,
        "started_at": run.started_at, "ended_at": run.ended_at, "status": run.status,
        "exit_code": run.exit_code, "write": run.write, "approval": approval,
        "timeout_seconds": run.timeout_seconds, "max_output_bytes": run.max_output_bytes,
        "artifacts": run.artifacts, "final_message": run.final_message,
    }
    target = run.folder / RECORD_FILE
    temporary = run.folder / (RECORD_FILE + ".tmp")
    temporary.write_text(json.dumps(record, indent=2), encoding="utf-8")
    temporary.replace(target)


def read_record(workspace: Path, run_id: str) -> dict | None:
    """A finished run's record from disk, for runs this process no longer remembers."""
    try:
        text = (run_folder(workspace, run_id) / RECORD_FILE).read_text(encoding="utf-8")
        record = json.loads(text)
    except (OSError, ValueError, AdapterError):
        return None
    if isinstance(record, dict):
        return record
    return None


def kill_group(process_group: int, sig: int) -> None:
    try:
        os.killpg(process_group, sig)
    except (ProcessLookupError, PermissionError):
        # Nothing left in the group (or it isn't ours to signal): that is the goal state.
        pass


async def terminate_tree(run: Run) -> None:
    """Stop the CLI and everything it started: polite SIGTERM to the group, then SIGKILL."""
    process = run.process
    if process is None:
        return
    group = process.pid  # start_new_session made the CLI the leader of its own group
    kill_group(group, signal.SIGTERM)
    try:
        await asyncio.wait_for(process.wait(), TERMINATE_GRACE_SECONDS)
    except TimeoutError:
        pass
    # Always follow up: a grandchild may ignore SIGTERM even after the leader has exited.
    kill_group(group, signal.SIGKILL)


async def emit(run: Run, event: dict) -> None:
    async with run.condition:
        event["seq"] = len(run.events)
        run.events.append(event)
        run.condition.notify_all()


class Adapter(ABC):
    """What the rest of Mula depends on."""

    name: str

    @abstractmethod
    async def start(self, task: str, workdir: Path, options: RunOptions | None = None) -> str: ...

    @abstractmethod
    def stream(self, run_id: str) -> AsyncIterator[dict]: ...

    @abstractmethod
    async def cancel(self, run_id: str) -> None: ...

    @abstractmethod
    def result(self, run_id: str) -> dict: ...


class CliAdapter(Adapter):
    """One configured backend. Codex, Claude Code and the generic command differ only in the
    configuration they carry and in how they read their login state."""

    def __init__(self, backend: Backend):
        self.backend = backend
        self.name = backend.name

    # --- start -------------------------------------------------------------------------------

    async def start(self, task: str, workdir: Path, options: RunOptions | None = None) -> str:
        options = options or RunOptions()
        backend = self.backend
        workspace = check_workspace(workdir)
        if is_disabled(workspace):
            raise AdapterError("disabled", "CLI adapters are switched off for this workspace.")
        if not backend.runnable:
            raise AdapterError("not_runnable", f"{backend.label} has no verified invocation yet. {backend.install_hint}")
        if not isinstance(task, str) or not task.strip() or "\x00" in task or len(task) > MAX_TASK_CHARS:
            raise AdapterError("bad_task", f"Use a task of 1-{MAX_TASK_CHARS} characters.")
        args = backend.read_only_args
        write_dirs = []
        if options.write:
            if options.approval is None:
                raise AdapterError("approval_required", "Write access needs the owner's approval for this run.")
            if backend.write_args is None:
                raise AdapterError("write_unsupported", f"{backend.label} has no verified write mode.")
            args = backend.write_args
            write_dirs = check_write_dirs(options.write_dirs, workspace)
        elif options.write_dirs:
            raise AdapterError("approval_required", "Extra writable folders need an approved write run.")
        environment = build_environment(backend)
        binary = shutil.which(backend.binary, path=environment.get("PATH"))
        if binary is None:
            raise AdapterError("not_installed", f"{backend.label} is not installed. {backend.install_hint}")

        argv = [binary, *args]
        for directory in write_dirs:
            if backend.add_dir_flag is None:
                raise AdapterError("write_unsupported", f"{backend.label} cannot be given extra folders.")
            argv += [backend.add_dir_flag, directory]
        stdin_text = None
        if backend.task_via == "stdin":
            stdin_text = task
        else:
            # `--` ends flag parsing, so a task like "--help" stays one literal argument.
            argv += ["--", task]

        run_id = uuid4().hex
        folder = run_folder(workspace, run_id)
        folder.mkdir(parents=True, mode=0o700)
        timeout = backend.timeout_seconds
        if options.timeout_seconds is not None:
            timeout = min(timeout, options.timeout_seconds)
        limit = backend.max_output_bytes
        if options.max_output_bytes is not None:
            limit = min(limit, options.max_output_bytes)
        run = Run(
            run_id=run_id, backend=backend.name, workspace=workspace, folder=folder,
            write=options.write, approval=options.approval, task_summary=summarize_task(task),
            timeout_seconds=timeout, max_output_bytes=limit, started_at=now(),
        )
        RUNS[run_id] = run
        write_record(run)
        prune_finished_runs()
        run.worker = asyncio.create_task(self.execute(run, argv, environment, stdin_text))
        return run_id

    # --- the engine --------------------------------------------------------------------------

    async def execute(self, run: Run, argv: list[str], environment: dict[str, str], stdin_text: str | None) -> None:
        feeder = None
        readers = []
        try:
            stdin_mode = asyncio.subprocess.DEVNULL
            if stdin_text is not None:
                stdin_mode = asyncio.subprocess.PIPE
            try:
                run.process = await asyncio.create_subprocess_exec(
                    *argv, cwd=run.folder, env=environment, stdin=stdin_mode,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                    start_new_session=True,
                )
            except OSError as error:
                logger.warning("cli run %s could not start: %s", run.run_id, type(error).__name__)
                run.stop_reason = "error"
                await emit(run, {"type": "line", "stream": "stderr", "text": "The CLI could not be started."})
                return
            run.status = "running"
            await emit(run, {"type": "status", "status": "running"})
            if stdin_text is not None:
                feeder = asyncio.create_task(self.feed(run.process, stdin_text))
            output_log = (run.folder / OUTPUT_FILE).open("a", encoding="utf-8")
            try:
                readers = [
                    asyncio.create_task(self.read(run, run.process.stdout, "stdout", output_log)),
                    asyncio.create_task(self.read(run, run.process.stderr, "stderr", output_log)),
                ]
                try:
                    await asyncio.wait_for(run.process.wait(), run.timeout_seconds)
                except TimeoutError:
                    run.stop_reason = run.stop_reason or "timeout"
                    await terminate_tree(run)
                # The leader is gone; kill any stragglers still holding the output pipes open.
                kill_group(run.process.pid, signal.SIGKILL)
                await asyncio.wait(readers, timeout=TERMINATE_GRACE_SECONDS)
            finally:
                output_log.close()
        finally:
            for pending in readers + ([feeder] if feeder else []):
                if not pending.done():
                    pending.cancel()
            await self.finish(run)

    async def feed(self, process: asyncio.subprocess.Process, text: str) -> None:
        try:
            process.stdin.write(text.encode("utf-8"))
            await process.stdin.drain()
            process.stdin.close()
        except (BrokenPipeError, ConnectionResetError):
            # The CLI exited before reading its task; its exit code tells the story.
            pass

    async def read(self, run: Run, stream: asyncio.StreamReader, label: str, output_log) -> None:
        display = PARSERS[self.backend.parser][0]
        pending = b""
        while True:
            chunk = await stream.read(4096)
            if not chunk:
                break
            if run.stop_reason == "output_limit":
                # Keep draining, but throw the bytes away: asyncio's process.wait() only finishes
                # once both pipes reach end-of-file, so a reader that stopped would hang the run.
                continue
            run.bytes_seen += len(chunk)
            if run.bytes_seen > run.max_output_bytes:
                run.stop_reason = run.stop_reason or "output_limit"
                kill_group(run.process.pid, signal.SIGKILL)
                continue
            pending += chunk
            *complete, pending = pending.split(b"\n")
            if len(pending) > MAX_LINE_BYTES:
                complete.append(pending)
                pending = b""
            for raw in complete:
                await self.handle_line(run, label, raw, display, output_log)
        if pending:
            await self.handle_line(run, label, pending, display, output_log)

    async def handle_line(self, run: Run, label: str, raw: bytes, display, output_log) -> None:
        text = raw[:MAX_LINE_BYTES].decode("utf-8", "replace").rstrip("\r")
        output_log.write(scrub(text) + "\n")
        shown = text
        if label == "stdout":
            run.stdout_lines.append(text)
            shown = display(text)
        if shown:
            await emit(run, {"type": "line", "stream": label, "text": scrub(shown)})

    async def finish(self, run: Run) -> None:
        process = run.process
        if process is not None and process.returncode is not None:
            run.exit_code = process.returncode
        if run.stop_reason is not None:
            run.status = run.stop_reason
        elif run.exit_code == 0:
            run.status = "succeeded"
        else:
            run.status = "failed"
        parser_final = PARSERS[self.backend.parser][1]
        run.final_message = scrub(parser_final(run.stdout_lines))
        run.artifacts = list_artifacts(run.folder)
        run.ended_at = now()
        write_record(run)
        async with run.condition:
            run.events.append({"type": "status", "status": run.status, "exitCode": run.exit_code, "seq": len(run.events)})
            run.done = True
            run.condition.notify_all()
        run.stdout_lines = []

    # --- stream / cancel / result ------------------------------------------------------------

    def find_run(self, run_id: str) -> Run:
        run = RUNS.get(run_id)
        if run is None or run.backend != self.name:
            raise AdapterError("unknown_run", "That run wasn't found.")
        return run

    async def stream(self, run_id: str) -> AsyncIterator[dict]:
        """Every event from the start, then new ones as they arrive. Safe to call again after a
        dropped connection: the run's events are kept until it is pruned."""
        run = self.find_run(run_id)
        index = 0
        while True:
            async with run.condition:
                await run.condition.wait_for(lambda: index < len(run.events) or run.done)
                batch = run.events[index:]
                index = len(run.events)
                finished = run.done
            for event in batch:
                yield event
            if finished:
                return

    async def cancel(self, run_id: str) -> None:
        run = self.find_run(run_id)
        if run.done:
            return
        run.stop_reason = run.stop_reason or "cancelled"
        await terminate_tree(run)
        if run.worker is not None:
            try:
                await asyncio.wait_for(asyncio.shield(run.worker), TERMINATE_GRACE_SECONDS * 3)
            except TimeoutError:
                logger.warning("cli run %s was slow to finish after cancel", run.run_id)

    def result(self, run_id: str) -> dict:
        run = self.find_run(run_id)
        if not run.done:
            raise AdapterError("not_finished", "That run is still going.")
        return {
            "runId": run.run_id, "status": run.status, "exitCode": run.exit_code,
            "finalMessage": run.final_message, "artifacts": list(run.artifacts),
        }

    # --- status ------------------------------------------------------------------------------

    def login_state(self, return_code: int, output: str) -> bool | None:
        """True/False when this CLI's status output says so, None when it can't be told."""
        return None

    async def status(self) -> dict:
        """installed / logged in / needs setup / error, plus the exact command the owner must run.
        Mula never logs in on the owner's behalf."""
        backend = self.backend
        checklist = []
        if not backend.binary:
            return status_result(backend, "needs_setup", "No command is configured.", [
                {"label": "Set the command in backends.json", "done": False}])
        environment = build_environment(backend)
        binary = shutil.which(backend.binary, path=environment.get("PATH"))
        checklist.append({"label": f"Install {backend.label}", "done": binary is not None})
        if binary is None:
            return status_result(backend, "needs_setup", f"{backend.label} is not installed.", checklist, backend.install_hint)
        if not backend.runnable:
            checklist.append({"label": "Mula's invocation for this CLI is verified", "done": False})
            return status_result(backend, "needs_setup", "Installed, but Mula has no verified invocation for it yet.", checklist, backend.install_hint)
        if backend.status_args is None:
            checklist.append({"label": "Log in (cannot be checked automatically)", "done": False, "command": backend.login_command})
            return status_result(backend, "installed", "Installed. Login state can't be checked automatically.", checklist, ready=True)
        try:
            process = await asyncio.create_subprocess_exec(
                binary, *backend.status_args, cwd=tempfile.gettempdir(), env=environment,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                start_new_session=True)
            try:
                stdout, _ = await asyncio.wait_for(process.communicate(), STATUS_TIMEOUT_SECONDS)
            except TimeoutError:
                kill_group(process.pid, signal.SIGKILL)
                await process.wait()
                return status_result(backend, "error", "The login check took too long.", checklist)
        except OSError:
            return status_result(backend, "error", "The login check could not be run.", checklist)
        logged_in = self.login_state(process.returncode, stdout.decode("utf-8", "replace"))
        if logged_in is None:
            return status_result(backend, "error", "The login check gave an answer Mula couldn't read.", checklist)
        checklist.append({"label": "Log in", "done": logged_in, "command": backend.login_command})
        if logged_in:
            return status_result(backend, "logged_in", "Installed and logged in.", checklist, ready=True)
        return status_result(backend, "installed", "Installed, but not logged in.", checklist)


def status_result(backend: Backend, state: str, detail: str, checklist: list[dict], next_step: str = "", ready: bool = False) -> dict:
    """`ready` is what the task form uses: a CLI can be started only when it is installed, verified
    and (where Mula can tell) logged in. "installed" alone may still mean "not logged in"."""
    command = ""
    for item in checklist:
        if not item["done"] and item.get("command"):
            command = item["command"]
    return {
        "name": backend.name, "label": backend.label, "state": state, "detail": detail,
        "checklist": checklist, "command": command, "hint": next_step, "ready": ready,
    }


def list_artifacts(folder: Path) -> list[str]:
    """Files the CLI left in its run folder (relative paths). Symlinks are skipped so a link can't
    point the result view at a file outside the folder."""
    found = []
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(folder).as_posix()
        if relative in ENGINE_FILES or relative.endswith(".tmp"):
            continue
        found.append(relative)
        if len(found) >= MAX_ARTIFACTS:
            break
    return found


class ClaudeCodeAdapter(CliAdapter):
    def login_state(self, return_code: int, output: str) -> bool | None:
        try:
            document = json.loads(output)
        except ValueError:
            return None
        if isinstance(document, dict) and isinstance(document.get("loggedIn"), bool):
            return document["loggedIn"]
        return None


class CodexAdapter(CliAdapter):
    """Codex CLI. Its invocation is unverified (see backends.json), so until it is filled in from
    `codex exec --help`, this adapter reports status but refuses to start."""

    def login_state(self, return_code: int, output: str) -> bool | None:
        return return_code == 0


class GenericAdapter(CliAdapter):
    """Any configured command with the same interface; it has no login to check."""
