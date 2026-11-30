"""Mula Connect: run your own Claude Code for shared Mula projects, on this computer.

In a project whose owner turned on Mula Connect, a message you send in Mula's chat doesn't run on
the Mula server. It comes here. This helper brings this computer's copy of the project's files up
to date, runs Claude Code in it with your own login (the `claude` you are signed in to), streams
the reply back to the chat for everyone on the project, uploads the files Claude changed, and saves
the chat's Claude session in Mula so the next message can continue it on whoever's computer
sends it. Allow / Deny prompts show in the chat; only you can answer them, since it's your computer.

Set two environment variables, never on the command line:

- MULA_CONNECT_KEY: a key from Settings → Connect a computer in Mula (shown once);
- MULA_URL: the Mula server, http://127.0.0.1:8000 unless Mula runs elsewhere.

If you picked "Local" as your coding agent in Mula, your messages are answered instead by a model
in Ollama on this computer (chat only: it sees the chat's text, not the files). Optional:
MULA_LOCAL_MODEL, the Ollama model to use (default: the first one `ollama list` shows), and
MULA_OLLAMA_URL (default http://127.0.0.1:11434). The helper tells Mula which agents this computer
can run each time it asks for work.

Optional: MULA_CONNECT_HOME, where the projects' copies live (default ~/MulaConnect). Each
project's `files` folder there is a mirror of the project in Mula: files you add or change in it
yourself are overwritten or removed at the next sync. Work in Mula's chat, not in that folder.

Run it with the backend's Python and leave it open while you use Mula:
    server/.venv/bin/python server/scripts/mula_connect.py

One-click Connect runs it once with `--setup claude` (or `codex`, or `claude,codex`): it links this
computer's login to your Mula account, adds each of your projects' Mula tools to Claude Code or Codex
(connect/agent_setup.py), prints what it did as JSON, and exits. Settings → Coding agents → Connect
does this for you; so does the one-line command the hosted site gives.
Problems go to stderr, never with the key.
"""
import asyncio
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import httpx

# Reuse the server's own Claude Code runner and file rules, so a turn here runs exactly as it
# would on the server: same arguments, same permission modes, never a bypass.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.features.claude_code import runner  # noqa: E402
from src.features.cli_adapters import registry  # noqa: E402
from src.features.cli_adapters.safety import build_environment  # noqa: E402
from src.features.connect import agent_setup, chat_models, codex, files, identities  # noqa: E402
from src.features.connect.sessions import claude_folder_name  # noqa: E402

DEFAULT_URL = "http://127.0.0.1:8000"
# Longer than the server's long-polls (25 s), so an empty poll ends on the server's side.
TIMEOUT = httpx.Timeout(60, connect=10)
MAX_RETRY_SECONDS = 30
# How often the helper tells Mula which Claude and ChatGPT logins this computer uses (linking).
IDENTITY_SECONDS = 30
# Turns this computer runs at once (in different chats).
MAX_RUNNING = 4
# Events are sent in small batches: a reply streams as hundreds of tokens.
FLUSH_SECONDS = 0.15
FLUSH_EVENTS = 50
# Below the server's MAX_BATCH_BYTES, leaving room for the JSON around the base64.
UPLOAD_BATCH_BYTES = 6_000_000
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
# A local model may load slowly the first time and write slowly on a small computer.
LOCAL_TIMEOUT = httpx.Timeout(600, connect=5)
OLLAMA_CHECK_TIMEOUT = httpx.Timeout(2)
LOCAL_FAILURES = chat_models.Failures(
    status=lambda status: f"Ollama on your computer couldn't answer ({status}). Check that the model is pulled, then send again.",
    midway="The local model stopped partway through. Send again to retry.",
    timeout="The local model took too long to answer. Try a smaller model.",
    unreachable="Couldn't reach Ollama on your computer. Start it, then send again.",
)
MISSING_SESSION_NOTE = ("This chat's earlier conversation ran on another computer and couldn't be brought here, so this "
                        "turn starts fresh. The chat's history is still in Mula; ask the person if you need context.")


def log(message: str) -> None:
    print(f"mula-connect: {message}", file=sys.stderr, flush=True)


def write_atomically(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, staging = tempfile.mkstemp(dir=target.parent, prefix=".mula-connect-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(staging, target)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def by_path(listing: dict) -> dict[str, str]:
    return {entry["path"]: entry["sha256"] for entry in listing["files"]}


def changed_since(synced: dict, local: dict) -> tuple[list[str], list[str]]:
    """What Claude changed on this computer since the last sync: (written paths, removed paths)."""
    before = by_path(synced)
    after = by_path(local)
    written = sorted(path for path, digest in after.items() if before.get(path) != digest)
    removed = sorted(path for path in before if path not in after)
    return written, removed


def upload_batches(folder: Path, written: list[str]) -> list[list[dict]]:
    batches = [[]]
    size = 0
    for path in written:
        data = (folder / path).read_bytes()
        if batches[-1] and size + len(data) > UPLOAD_BATCH_BYTES:
            batches.append([])
            size = 0
        batches[-1].append({"path": path, "content_b64": base64.b64encode(data).decode("ascii")})
        size += len(data)
    return batches


def with_cwd(data: bytes, folder: Path) -> bytes:
    """A session file from another computer, pointed at this computer's folder. Lines that aren't
    JSON objects with a `cwd` are kept exactly as they were."""
    lines = []
    for line in data.decode("utf-8", "replace").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            lines.append(line)
            continue
        if isinstance(entry, dict) and isinstance(entry.get("cwd"), str):
            entry["cwd"] = str(folder)
            line = json.dumps(entry, ensure_ascii=False)
        lines.append(line)
    return ("\n".join(lines) + "\n").encode("utf-8")


def first_cwd(data: bytes) -> str | None:
    """The folder a session last ran in, from its first line that names one."""
    for line in data.decode("utf-8", "replace").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict) and isinstance(entry.get("cwd"), str):
            return entry["cwd"]
    return None


def moved_note(folder: Path) -> str:
    return (f"This chat now continues on another teammate's computer. The project's files are the same, synced by Mula, "
            f"but they are in {folder} here, not in the folder named earlier in this conversation. Work in this folder.")


def session_file(folder: Path, session_id: str) -> Path:
    return Path.home() / ".claude" / "projects" / claude_folder_name(folder) / f"{session_id}.jsonl"


class MulaError(RuntimeError):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


def join_notes(first: str | None, second: str) -> str:
    if first:
        return f"{first}\n\n{second}"
    return second


class Helper:
    def __init__(self, client: httpx.AsyncClient, home: Path, ollama_url: str = DEFAULT_OLLAMA_URL):
        # The client carries the server's address and the device key (see main).
        self.client = client
        self.home = home
        self.running: set[asyncio.Task] = set()
        # Ollama gets a client of its own, so the device key never goes anywhere but Mula.
        self.ollama_url = ollama_url.rstrip("/")
        self.local = httpx.AsyncClient(timeout=LOCAL_TIMEOUT)
        # When the logins were last reported (the event loop's clock); None until the first time.
        self.identities_reported: float | None = None

    # --- folders -----------------------------------------------------------------------------

    def project_folder(self, project_id: str, part: str) -> Path:
        folder = self.home / "projects" / project_id / part
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        return folder.resolve()

    # --- the server --------------------------------------------------------------------------

    async def call(self, method: str, path: str, project_id: str | None = None, **options) -> httpx.Response:
        headers = options.pop("headers", {})
        if project_id is not None:
            headers["X-Mula-Project"] = project_id
        response = await self.client.request(method, path, headers=headers, **options)
        if response.status_code >= 400:
            detail = response.text[:300]
            try:
                detail = response.json().get("detail", detail)
            except (json.JSONDecodeError, AttributeError):
                pass
            raise MulaError(f"{method} {path.split('?')[0]} failed ({response.status_code}): {detail}", response.status_code)
        return response

    async def run(self) -> None:
        me = (await self.call("GET", "/api/connect/me")).json()
        log(f"connected as {me['username']}; waiting for your messages in Mula (Ctrl+C to stop)")
        delay = 1
        while True:
            await self.report_identities_if_due()
            try:
                agents = await self.agents()
                job = (await self.call("GET", "/api/connect/jobs", headers={"X-Mula-Agents": ",".join(agents)})).json()["job"]
                delay = 1
            except MulaError as error:
                if error.status == 401:
                    # A revoked key: retrying can't help.
                    raise
                log(f"Mula refused to hand out work ({error.status}); retrying in {delay} s")
                await asyncio.sleep(delay)
                delay = min(delay * 2, MAX_RETRY_SECONDS)
                continue
            except httpx.HTTPError as error:
                log(f"can't reach Mula ({type(error).__name__}); retrying in {delay} s")
                await asyncio.sleep(delay)
                delay = min(delay * 2, MAX_RETRY_SECONDS)
                continue
            if job is None:
                continue
            if len(self.running) >= MAX_RUNNING:
                log("too many turns at once; this one waits for a free slot")
                await asyncio.wait(self.running, return_when=asyncio.FIRST_COMPLETED)
            task = asyncio.create_task(self.run_job(job))
            self.running.add(task)
            task.add_done_callback(self.running.discard)

    # --- what this computer can run -----------------------------------------------------------

    async def identities(self) -> dict:
        """Which Claude and ChatGPT logins this computer uses: fingerprints and masked labels only
        (connect/identities.py)."""
        return {"claude": await identities.claude_identity(),
                "codex": identities.codex_identity(identities.codex_home(codex.environment()))}

    async def report_identities_if_due(self) -> None:
        """Tells Mula on start and every IDENTITY_SECONDS, so linking an agent in Settings and the
        check before each Claude or ChatGPT turn see the login this computer uses now."""
        loop = asyncio.get_running_loop()
        if self.identities_reported is not None and loop.time() - self.identities_reported < IDENTITY_SECONDS:
            return
        self.identities_reported = loop.time()
        try:
            await self.call("POST", "/api/connect/identities", json=await self.identities())
        except (httpx.HTTPError, MulaError) as error:
            log(f"couldn't tell Mula which Claude and ChatGPT logins this computer uses: {error}")

    async def set_up(self, wanted: list[str]) -> dict:
        """One-click Connect: link this computer's logins and add every project's Mula tools to Claude
        Code or Codex. Problems with one agent or server are reported, not raised."""
        report = await self.identities()
        body = {"agents": wanted, "identities": {agent: report[agent] for agent in wanted}}
        result = (await self.call("POST", "/api/connect/setup", json=body)).json()
        root = Path(__file__).resolve().parents[2]
        header_script = Path(__file__).resolve().parent / "mula_mcp_header.py"
        claude_backend = registry.ADAPTERS["claude-session"].backend
        claude_env = build_environment(claude_backend)
        claude_binary = shutil.which(claude_backend.binary, path=claude_env.get("PATH"))
        codex_config = identities.codex_home(codex.environment()) / "config.toml"
        added: list[dict] = []
        skipped: list[dict] = []
        for raw in result.get("servers", []):
            try:
                server = agent_setup.checked_server(raw)
                if server["agent"] == "claude":
                    if claude_binary is None:
                        raise agent_setup.SetupError(identities.CLAUDE_NOT_INSTALLED)
                    agent_setup.save_key(root, server)
                    helper = agent_setup.header_command(Path(sys.executable), header_script, server["project_id"], "claude")
                    reason = agent_setup.add_to_claude(claude_binary, server, helper, claude_env)
                else:
                    reason = agent_setup.add_to_codex(codex_config, server)
            except (agent_setup.SetupError, OSError, subprocess.SubprocessError) as error:
                reason = str(error)
            entry = {"project": raw.get("project"), "name": raw.get("name"), "agent": raw.get("agent")}
            if reason is None:
                added.append(entry)
            else:
                skipped.append({**entry, "reason": reason})
        return {"agents": result.get("agents", {}), "added": added, "skipped": skipped}

    async def agents(self) -> list[str]:
        """The coding agents this computer can run, told to Mula on every poll. Claude Code is always
        offered (a missing `claude` fails its turn with a clear message, as before); Codex when its
        CLI is installed (or comes with the ChatGPT app); Local only while Ollama answers with at
        least one model."""
        agents = ["claude"]
        if codex.find_binary(codex.environment()) is not None:
            agents.append("codex")
        if await self.ollama_models():
            agents.append("local")
        return agents

    async def ollama_models(self) -> list[str]:
        try:
            response = await self.local.get(f"{self.ollama_url}/api/tags", timeout=OLLAMA_CHECK_TIMEOUT)
            models = response.json().get("models", [])
        except (httpx.HTTPError, json.JSONDecodeError, AttributeError):
            return []
        if response.status_code != 200 or not isinstance(models, list):
            return []
        return [model["name"] for model in models if isinstance(model, dict) and isinstance(model.get("name"), str)]

    async def local_model(self) -> str | None:
        chosen = os.environ.get("MULA_LOCAL_MODEL", "").strip()
        if chosen:
            return chosen
        models = await self.ollama_models()
        if not models:
            return None
        return models[0]

    # --- syncing -----------------------------------------------------------------------------

    async def pull(self, project_id: str, folder: Path) -> dict:
        """Makes the local copy match Mula's, and returns Mula's manifest as of now."""
        remote = (await self.call("GET", "/api/connect/files/manifest", project_id)).json()
        local = by_path(files.manifest(folder))
        wanted = by_path(remote)
        for path, digest in wanted.items():
            if local.get(path) != digest:
                content = await self.call("GET", "/api/connect/files/content", project_id, params={"path": path})
                write_atomically(files.inside(folder, files.relative_path(path)), content.content)
        for path in local:
            if path not in wanted:
                files.inside(folder, files.relative_path(path)).unlink(missing_ok=True)
        return remote

    async def push(self, project_id: str, folder: Path, synced: dict) -> int:
        """Uploads what changed since `synced`; returns how many files were written or removed."""
        written, removed = changed_since(synced, files.manifest(folder))
        if not written and not removed:
            return 0
        version = synced["version"]
        batches = upload_batches(folder, written)
        for number, batch in enumerate(batches):
            deletions = []
            if number == len(batches) - 1:
                deletions = removed
            body = {"base_version": version, "put": batch, "delete": deletions}
            version = (await self.call("POST", "/api/connect/files/changes", project_id, json=body)).json()["version"]
        return len(written) + len(removed)

    async def restore_session(self, project_id: str, chat_id: str, session_id: str, folder: Path) -> tuple[bool, bool]:
        """Puts the chat's session where this computer's Claude Code looks. Returns (restored, moved):
        moved when it last ran in another folder, so Claude is told where the files are now."""
        target = session_file(folder, session_id)
        try:
            response = await self.call("GET", f"/api/connect/sessions/{chat_id}", project_id)
        except MulaError:
            # Mula has no copy (for example, the server lost it in a restart), but this computer
            # still has its own from an earlier turn: resume that one. Starting it as a new session
            # instead would fail, because Claude Code refuses an id that already has a file.
            return target.is_file(), False
        write_atomically(target, with_cwd(response.content, folder))
        previous = first_cwd(response.content)
        return True, previous is not None and previous != str(folder)

    async def save_session(self, project_id: str, chat_id: str, session_id: str, folder: Path) -> None:
        path = session_file(folder, session_id)
        if path.is_file():
            await self.call("PUT", f"/api/connect/sessions/{chat_id}", project_id, content=path.read_bytes())

    # --- one turn ----------------------------------------------------------------------------

    async def follow_commands(self, job: dict, turn: runner.Turn) -> None:
        """Allow / Deny, interrupt and stop from Mula's chat, until the job ends."""
        while True:
            try:
                commands = (await self.call("GET", f"/api/connect/jobs/{job['id']}/commands")).json()["commands"]
            except MulaError:
                # The job is gone on the server (stopped, or the server restarted): stop here too.
                turn.release()
                return
            except httpx.HTTPError:
                await asyncio.sleep(1)
                continue
            for command in commands:
                if command["type"] == "answer":
                    # turn.answer, not decide: Mula already showed the answer in the chat.
                    turn.answer(command["request_id"], command["allow"] is True)
                elif command["type"] == "interrupt":
                    turn.interrupt()
                elif command["type"] == "stop":
                    turn.release()

    async def send_events(self, job: dict, events: list[dict]) -> None:
        if events:
            await self.call("POST", f"/api/connect/jobs/{job['id']}/events", json={"events": events})

    async def follow_stop(self, job: dict, stopping: asyncio.Event) -> None:
        """Stop and interrupt from Mula's chat for a Local answer, which asks nothing else."""
        while not stopping.is_set():
            try:
                commands = (await self.call("GET", f"/api/connect/jobs/{job['id']}/commands")).json()["commands"]
            except MulaError:
                stopping.set()
                return
            except httpx.HTTPError:
                await asyncio.sleep(1)
                continue
            if any(command["type"] in ("stop", "interrupt") for command in commands):
                stopping.set()

    async def run_local(self, job: dict) -> None:
        """A Local answer: Ollama on this computer reads the prompt Mula sent and streams its reply.
        Chat only, so nothing is pulled or uploaded."""
        log(f"answering in {job['project_name']} with a local model")
        stopping = asyncio.Event()
        commands = asyncio.create_task(self.follow_stop(job, stopping))
        try:
            messages = job.get("messages")
            model = await self.local_model()
            if not isinstance(messages, list) or not messages:
                await self.send_events(job, [{"type": "error", "detail": "Mula sent this computer an empty message."}])
            elif model is None:
                await self.send_events(job, [{"type": "error", "detail": LOCAL_FAILURES.unreachable}])
            else:
                note = f"Answered by {model} on the sender's computer (Ollama), which can't see or change the project's files."
                await self.send_events(job, [{"type": "answered_by", "model": model, "note": note}])
                body = {"model": model, "messages": messages, "stream": True}
                events = chat_models.stream_completion(self.local, f"{self.ollama_url}/v1/chat/completions", body, {}, stopping, LOCAL_FAILURES)
                await self.send_batched(job, events)
        except Exception as error:  # Report any failure in the chat, then carry on with the next job.
            log(f"the local answer failed: {error}")
            try:
                await self.send_events(job, [{"type": "error", "detail": f"Mula Connect on the sender's computer: {str(error)[:300]}"}])
            except (httpx.HTTPError, MulaError):
                pass
        finally:
            commands.cancel()
            try:
                await self.call("POST", f"/api/connect/jobs/{job['id']}/finish")
            except (httpx.HTTPError, MulaError) as error:
                log(f"couldn't tell Mula the turn ended: {error}")

    async def send_batched(self, job: dict, events) -> None:
        """Sends a stream of events in small batches, errors and the result at once."""
        batch = []
        loop = asyncio.get_running_loop()
        last_flush = loop.time()
        async for event in events:
            batch.append(event)
            urgent = event["type"] in ("error", "result")
            if urgent or len(batch) >= FLUSH_EVENTS or loop.time() - last_flush > FLUSH_SECONDS:
                await self.send_events(job, batch)
                batch = []
                last_flush = loop.time()
        await self.send_events(job, batch)

    async def run_job(self, job: dict) -> None:
        if job.get("agent") == "local":
            await self.run_local(job)
            return
        project_id = job["project_id"]
        log(f"running your message in {job['project_name']} ({job['mode']})")
        folder = self.project_folder(project_id, "files")
        workspace = self.project_folder(project_id, "workspace")
        commands = None
        try:
            synced = await self.pull(project_id, folder)
            if job.get("agent") == "codex":
                turn = await self.start_codex(job, folder)
            else:
                turn = await self.start_claude(job, folder, workspace)
            commands = asyncio.create_task(self.follow_commands(job, turn))
            conversation, result = await self.stream(job, turn)
            # Files first, then the result: the chat shows the reply as finished only once the
            # project in Mula has the agent's changes.
            if job["push_files"]:
                changed = await self.push(project_id, folder, synced)
                log(f"uploaded {changed} changed file(s)")
            if job.get("agent") == "codex":
                self.remember_codex_thread(project_id, job["chat_id"], turn.thread_id)
            else:
                await self.save_session(project_id, job["chat_id"], conversation, folder)
            if result is not None:
                await self.send_events(job, [result])
        except Exception as error:  # Report any failure in the chat, then carry on with the next job.
            log(f"the turn failed: {error}")
            try:
                await self.send_events(job, [{"type": "error", "detail": f"Mula Connect on the sender's computer: {str(error)[:300]}"}])
            except (httpx.HTTPError, MulaError):
                pass
        finally:
            if commands is not None:
                commands.cancel()
            try:
                await self.call("POST", f"/api/connect/jobs/{job['id']}/finish")
            except (httpx.HTTPError, MulaError) as error:
                log(f"couldn't tell Mula the turn ended: {error}")

    async def start_claude(self, job: dict, folder: Path, workspace: Path) -> runner.Turn:
        resume = job["resume"]
        note = job["system_note"]
        if resume:
            restored, moved = await self.restore_session(job["project_id"], job["chat_id"], job["session_id"], folder)
            if not restored:
                resume = False
                note = join_notes(note, MISSING_SESSION_NOTE)
            elif moved:
                note = join_notes(note, moved_note(folder))
        return await runner.begin(job["chat_id"], workspace, folder, job["message"], job["session_id"], resume, job["mode"], note)

    async def start_codex(self, job: dict, folder: Path) -> codex.CodexTurn:
        """Resumes the chat's Codex thread when this computer still has it; otherwise starts a new
        one from Mula's prompt, which carries the chat's earlier messages. Codex threads stay on the
        computer that made them, so a teammate's next Codex turn starts a new thread the same way."""
        thread_id = self.codex_threads(job["project_id"]).get(job["chat_id"])
        if thread_id is not None and not codex.session_exists(codex.environment(), thread_id):
            thread_id = None
        if thread_id is None:
            messages = job.get("messages")
            if not isinstance(messages, list):
                raise codex.CodexError("Mula sent this computer an empty message.")
            prompt = codex.first_prompt(messages)
        else:
            prompt = job["message"]
        log(f"answering with Codex ({codex.SANDBOX_FOR_MODE.get(job['mode'], '?')})")
        await self.send_events(job, [{"type": "answered_by", "model": "Codex", "note": codex.NOTE}])
        # Optional: a model for Codex other than the one in ~/.codex/config.toml.
        model = os.environ.get("MULA_CODEX_MODEL", "").strip() or None
        return await codex.begin(folder, prompt, thread_id, job["mode"], model)

    def codex_threads_file(self, project_id: str) -> Path:
        return self.project_folder(project_id, "workspace") / "codex-threads.json"

    def codex_threads(self, project_id: str) -> dict[str, str]:
        """Which Codex thread each chat is on, on this computer. A damaged file means none."""
        try:
            saved = json.loads(self.codex_threads_file(project_id).read_text())
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(saved, dict):
            return {}
        return {chat: thread for chat, thread in saved.items()
                if isinstance(chat, str) and isinstance(thread, str) and codex.THREAD_ID.fullmatch(thread)}

    def remember_codex_thread(self, project_id: str, chat_id: str, thread_id: str | None) -> None:
        if thread_id is None or not codex.THREAD_ID.fullmatch(thread_id):
            return
        threads = self.codex_threads(project_id)
        threads[chat_id] = thread_id
        write_atomically(self.codex_threads_file(project_id), json.dumps(threads).encode("utf-8"))

    async def stream(self, job: dict, turn: runner.Turn) -> tuple[str, dict | None]:
        """Sends the turn's events in small batches. Holds back the result (see run_job) and returns
        it, with the Claude conversation the chat is now on (a `/clear` starts a new one)."""
        conversation = job["session_id"]
        result = None
        batch = []
        loop = asyncio.get_running_loop()
        last_flush = loop.time()
        async for event in turn.events():
            kind = event["type"]
            if kind == "init" and event.get("session_id"):
                conversation = event["session_id"]
            if kind == "reset" and event.get("conversation_id"):
                conversation = event["conversation_id"]
            if kind in ("unsupported_request", "user"):
                continue
            if kind == "result":
                result = event
                continue
            batch.append(event)
            urgent = kind in ("permission_request", "permission_answered", "error", "init")
            if urgent or len(batch) >= FLUSH_EVENTS or loop.time() - last_flush > FLUSH_SECONDS:
                await self.send_events(job, batch)
                batch = []
                last_flush = loop.time()
        await self.send_events(job, batch)
        return conversation, result

    async def close(self) -> None:
        for task in list(self.running):
            task.cancel()
        await self.client.aclose()
        await self.local.aclose()


def setup_agents(argv: list[str]) -> list[str] | None:
    """The agents after `--setup` (claude, codex or both), None without it. Anything else is refused."""
    if len(argv) == 0:
        return None
    if len(argv) != 2 or argv[0] != "--setup":
        raise SystemExit("usage: mula_connect.py [--setup claude|codex|claude,codex]")
    wanted = list(dict.fromkeys(part.strip() for part in argv[1].split(",") if part.strip()))
    if not wanted or any(agent not in agent_setup.AGENTS for agent in wanted):
        raise SystemExit("--setup takes claude, codex or claude,codex")
    return wanted


async def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    setup = setup_agents(argv)
    key = os.environ.get("MULA_CONNECT_KEY", "").strip()
    if not key:
        log("set MULA_CONNECT_KEY to a key from Settings → Connect a computer in Mula")
        return 2
    base_url = os.environ.get("MULA_URL", DEFAULT_URL).strip() or DEFAULT_URL
    home = Path(os.environ.get("MULA_CONNECT_HOME", "").strip() or Path.home() / "MulaConnect")
    client = httpx.AsyncClient(base_url=base_url.rstrip("/"), headers={"Authorization": f"Bearer {key}"}, timeout=TIMEOUT)
    ollama_url = os.environ.get("MULA_OLLAMA_URL", "").strip() or DEFAULT_OLLAMA_URL
    helper = Helper(client, home, ollama_url)
    try:
        if setup is not None:
            print(json.dumps(await helper.set_up(setup)))
            return 0
        await helper.run()
    except MulaError as error:
        log(str(error))
        return 1
    finally:
        await helper.close()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        log("stopped")
