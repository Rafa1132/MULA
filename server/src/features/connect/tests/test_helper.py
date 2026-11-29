"""The Mula Connect helper (scripts/mula_connect.py) against the real app, in one process.

The stand-in `claude` (claude_code/tests/support/fake_claude.py) plays the sender's own Claude Code;
no network, model or login. Claude's session files go to a temporary home, never the real one."""
import asyncio
import base64
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx

from src.common import config
from src.features.claude_code import runner, service as claude_service
from src.features.claude_code.tests.test_runner import install_fake_claude
from src.features.cli_adapters import service as cli_service
from src.features.connect import identities, jobs
from tests.support.linked_agents import FINGERPRINTS, LABELS, link_agent
from src.features.connect.tests.test_codex import calls, install_fake_codex
from src.main import app
from tests.support.account_fixture import AccountFixture

SCRIPT = Path(__file__).resolve().parents[4] / "scripts" / "mula_connect.py"
spec = importlib.util.spec_from_file_location("mula_connect", SCRIPT)
mula_connect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mula_connect)


def fake_ollama(request: httpx.Request) -> httpx.Response:
    """Ollama on "this computer": one model, and a streamed answer that echoes the last message."""
    if request.url.path == "/api/tags":
        return httpx.Response(200, json={"models": [{"name": "qwen3:4b"}]})
    body = json.loads(request.content)
    last = body["messages"][-1]["content"]
    chunks = [{"choices": [{"delta": {"content": "Local says: "}}]}, {"choices": [{"delta": {"content": last}}]}]
    stream = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks) + "data: [DONE]\n\n"
    FAKE_OLLAMA_REQUESTS.append(body)
    return httpx.Response(200, content=stream.encode(), headers={"Content-Type": "text/event-stream"})


FAKE_OLLAMA_REQUESTS: list[dict] = []


async def local_begin(chat_id, workspace, folder, message, session_id, resume, mode, note):
    """runner.begin without the one-turn-per-chat registry: in this test the server's RemoteTurn
    for the same chat is in that registry too, which on two real computers it never is."""
    turn = runner.Turn(workspace, folder)
    await turn.start(message, session_id, resume, mode, note)
    return turn


class PureHelperTests(unittest.TestCase):
    def test_only_what_claude_changed_is_uploaded(self):
        synced = {"files": [{"path": "a.md", "sha256": "1"}, {"path": "b.md", "sha256": "2"}, {"path": "gone.md", "sha256": "3"}]}
        local = {"files": [{"path": "a.md", "sha256": "1"}, {"path": "b.md", "sha256": "changed"}, {"path": "new.md", "sha256": "4"}]}
        self.assertEqual(mula_connect.changed_since(synced, local), (["b.md", "new.md"], ["gone.md"]))

    def test_large_changes_go_up_in_batches(self):
        with tempfile.TemporaryDirectory() as name, patch.object(mula_connect, "UPLOAD_BATCH_BYTES", 10):
            folder = Path(name)
            for path in ("a", "b", "c"):
                (folder / path).write_bytes(b"123456")
            batches = mula_connect.upload_batches(folder, ["a", "b", "c"])
        self.assertEqual([[item["path"] for item in batch] for batch in batches], [["a"], ["b"], ["c"]])
        self.assertEqual(base64.b64decode(batches[0][0]["content_b64"]), b"123456")

    def test_a_session_from_another_computer_points_at_this_folder(self):
        data = b'{"cwd": "/Users/sari/MulaConnect/p/files", "type": "user"}\nnot json\n{"type": "summary"}\n'
        lines = mula_connect.with_cwd(data, Path("/Users/budi/MulaConnect/p/files")).decode().splitlines()
        self.assertEqual(json.loads(lines[0]), {"cwd": "/Users/budi/MulaConnect/p/files", "type": "user"})
        self.assertEqual(lines[1:], ["not json", '{"type": "summary"}'])
        self.assertEqual(mula_connect.first_cwd(data), "/Users/sari/MulaConnect/p/files", "where it last ran, to tell Claude it moved")


class RestoreSessionTests(unittest.IsolatedAsyncioTestCase):
    """Mula has no copy of the chat's session (a server restart lost it)."""

    async def asyncSetUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        home_patch = patch.object(Path, "home", lambda: self.root / "home")
        home_patch.start()
        self.addCleanup(home_patch.stop)
        self.helper = mula_connect.Helper(httpx.AsyncClient(), self.root / "connect-home")
        self.addAsyncCleanup(self.helper.close)

        async def no_saved_session(*args, **kwargs):
            raise mula_connect.MulaError("There is no saved session for this chat yet.", 404)

        self.helper.call = no_saved_session
        self.folder = self.root / "files"

    async def test_this_computers_own_copy_is_resumed(self):
        local = mula_connect.session_file(self.folder, "s-1")
        local.parent.mkdir(parents=True)
        local.write_text('{"type": "user"}\n')
        self.assertEqual(await self.helper.restore_session("p", "c", "s-1", self.folder), (True, False))
        self.assertEqual(local.read_text(), '{"type": "user"}\n', "left as it was")

    async def test_without_any_copy_the_turn_starts_fresh(self):
        self.assertEqual(await self.helper.restore_session("p", "c", "s-1", self.folder), (False, False))


class HelperTurnTests(AccountFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        for patcher in (patch.object(config, "MULA_CHAT_RUNTIME", "claude-code"), patch.object(cli_service, "DATA_DIR", self.data_dir),
                        patch.object(mula_connect, "runner", SimpleNamespace(begin=local_begin, Turn=runner.Turn)),
                        patch.object(Path, "home", lambda: self.data_dir / "home")):
            patcher.start()
            self.addCleanup(patcher.stop)
        install_fake_claude(self, self.data_dir)
        self.codex_home = install_fake_codex(self, self.data_dir / "codex")
        # "This computer" is signed in to the logins linked below (connect/identities.py reads real ones).
        logins = {agent: {"fingerprint": FINGERPRINTS[agent], "label": LABELS[agent]} for agent in FINGERPRINTS}

        async def claude_login():
            return logins["claude"]

        for patcher in (patch.object(identities, "claude_identity", claude_login),
                        patch.object(identities, "codex_identity", lambda home: logins["codex"])):
            patcher.start()
            self.addCleanup(patcher.stop)
        for agent in FINGERPRINTS:
            link_agent(self.account["id"], agent)
        for registry in (runner.LIVE, jobs.HELPERS, jobs.JOBS):
            self.addCleanup(registry.clear)
        self.assertEqual(self.client.patch("/api/project/connect", json={"enabled": True}).status_code, 200)
        self.assertEqual(self.client.put("/api/project/coding-agent", json={"agent": "claude"}, headers={"X-Mula-Project": self.project["id"]}).status_code, 200)
        secret = self.client.post("/api/connect/keys", json={"label": "laptop"}).json()["secret"]
        transport = httpx.ASGITransport(app=app)
        cookie = "; ".join(f"{name}={value}" for name, value in self.client.cookies.items())
        self.page = httpx.AsyncClient(transport=transport, base_url="http://test",
                                      headers={"X-Mula-Project": self.project["id"], "Cookie": cookie})
        device = httpx.AsyncClient(transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {secret}"})
        self.home = self.data_dir / "connect-home"
        self.helper = mula_connect.Helper(device, self.home)
        # Never the real Ollama on the computer running the tests.
        await self.helper.local.aclose()
        self.helper.local = httpx.AsyncClient(transport=httpx.MockTransport(fake_ollama))
        FAKE_OLLAMA_REQUESTS.clear()
        self.running = asyncio.ensure_future(self.helper.run())
        self.addAsyncCleanup(self.stop_helper)
        self.addAsyncCleanup(self.page.aclose)
        self.master = claude_service.working_folder(self.project["id"])
        (self.master / "brief.md").write_text("Thank Sari for the cake")
        # Let the helper's first long-poll reach the server, so it counts as online.
        for _ in range(100):
            if jobs.is_online(self.account["id"]):
                break
            await asyncio.sleep(0.02)

    async def stop_helper(self):
        self.running.cancel()
        await asyncio.gather(self.running, return_exceptions=True)
        await self.helper.close()

    async def test_the_helper_syncs_runs_claude_and_uploads_the_allowed_write(self):
        send = asyncio.ensure_future(self.page.post("/api/agents/operator/chat",
                                                    json={"message": "ask-write", "stream": True, "permission_mode": "manual"}))
        # Wait for the prompt to reach the server, then answer it as the sender, in the chat.
        for _ in range(250):
            waiting = [turn for turn in jobs.JOBS.values() if turn.pending]
            if waiting:
                break
            await asyncio.sleep(0.02)
        self.assertTrue(waiting, "the helper passed Claude's prompt to the chat")
        turn = waiting[0]
        allowed = await self.page.post(f"/api/claude/chats/{turn.chat_id}/permissions/{next(iter(turn.pending))}", json={"allow": True})
        self.assertEqual(allowed.status_code, 204, allowed.text)
        response = await asyncio.wait_for(send, 20)
        events = [json.loads(line) for line in response.text.splitlines()]
        kinds = [event["type"] for event in events]
        self.assertEqual(kinds[-2:], ["result", "done"], kinds)
        self.assertIn("permission_answered", kinds)
        # The project in Mula now has Claude's file, written on "the sender's computer".
        self.assertEqual((self.master / "note.txt").read_text(), "hi")
        local = self.home / "projects" / self.project["id"] / "files"
        self.assertEqual((local / "brief.md").read_text(), "Thank Sari for the cake", "the helper synced the project first")
        self.assertEqual(json.loads((local / "seen.json").read_text())["cwd"], str(local.resolve()), "Claude ran in the local copy")
        for _ in range(100):
            if not jobs.JOBS:
                break
            await asyncio.sleep(0.02)
        self.assertEqual(jobs.JOBS, {}, "the helper finished the job")
        saved = (await self.page.get(f"/api/chats/{turn.chat_id}")).json()["messages"]
        self.assertEqual(saved[-1]["text"], "Done: allow")

    async def test_a_plan_turn_uploads_nothing(self):
        response = await asyncio.wait_for(self.page.post("/api/agents/operator/chat",
                                                         json={"message": "hello", "stream": True, "permission_mode": "plan"}), 20)
        kinds = [json.loads(line)["type"] for line in response.text.splitlines()]
        self.assertEqual(kinds[-2:], ["result", "done"], kinds)
        self.assertFalse((self.master / "seen.json").exists(), "the stand-in's own file stayed on the helper")

    async def test_a_local_answer_comes_from_ollama_on_this_computer_and_changes_nothing(self):
        self.assertEqual(jobs.helper_for(self.account["id"]).agents, ("claude", "codex", "local"), "the helper told Mula Codex and Ollama are there")
        chosen = await self.page.put("/api/project/coding-agent", json={"agent": "local"})
        self.assertEqual(chosen.status_code, 200, chosen.text)
        response = await asyncio.wait_for(self.page.post("/api/agents/operator/chat",
                                                         json={"message": "hello there", "stream": True, "permission_mode": "acceptEdits"}), 20)
        events = [json.loads(line) for line in response.text.splitlines()]
        kinds = [event["type"] for event in events]
        self.assertEqual(kinds[-2:], ["result", "done"], kinds)
        self.assertIn("answered_by", kinds)
        self.assertEqual("".join(event["content"] for event in events if event["type"] == "token"), "Local says: hello there")
        request = FAKE_OLLAMA_REQUESTS[-1]
        self.assertEqual(request["model"], "qwen3:4b")
        self.assertEqual(request["messages"][0]["role"], "system")
        self.assertEqual(request["messages"][-1], {"role": "user", "content": "hello there"})
        self.assertFalse((self.home / "projects" / self.project["id"] / "files" / "brief.md").exists(), "nothing was synced")
        for _ in range(100):
            if not jobs.JOBS:
                break
            await asyncio.sleep(0.02)
        self.assertEqual(jobs.JOBS, {}, "the helper finished the job")
        chat_id = events[0]["chat_id"]
        saved = (await self.page.get(f"/api/chats/{chat_id}")).json()["messages"]
        self.assertEqual(saved[-1]["text"], "Local says: hello there")
        self.assertIn("local model", saved[-1]["note"])

    async def send_and_read(self, message, mode, chat_id=None):
        body = {"message": message, "stream": True, "permission_mode": mode}
        if chat_id is not None:
            body["chat_id"] = chat_id
        response = await asyncio.wait_for(self.page.post("/api/agents/operator/chat", json=body), 20)
        self.assertEqual(response.status_code, 200, response.text)
        events = [json.loads(line) for line in response.text.splitlines()]
        for _ in range(100):
            if not jobs.JOBS:
                break
            await asyncio.sleep(0.02)
        return events

    async def test_codex_answers_uploads_its_change_and_resumes_its_thread(self):
        self.assertEqual((await self.page.put("/api/project/coding-agent", json={"agent": "codex"})).status_code, 200)
        events = await self.send_and_read("please write a note", "acceptEdits")
        kinds = [event["type"] for event in events]
        self.assertEqual(kinds[-2:], ["result", "done"], kinds)
        self.assertIn("answered_by", kinds)
        self.assertIn("tool_use", kinds)
        self.assertEqual((self.master / "codex-note.txt").read_text(), "from codex", "Codex's file reached the project in Mula")
        first = calls(self.codex_home)[-1]
        self.assertIn("You are Codex", first["prompt"], "a new thread gets Mula's rules")
        self.assertEqual(first["cwd"], str((self.home / "projects" / self.project["id"] / "files").resolve()))
        chat_id = events[0]["chat_id"]
        saved = (await self.page.get(f"/api/chats/{chat_id}")).json()["messages"]
        self.assertEqual(saved[-1]["text"], "Codex saw: please write a note")
        self.assertIn("Codex (ChatGPT)", saved[-1]["note"])
        # The next message on this computer continues the same Codex thread with just the message.
        events = await self.send_and_read("and now?", "plan", chat_id)
        second = calls(self.codex_home)[-1]
        self.assertEqual(second["argv"][:2], ["exec", "resume"])
        self.assertEqual(second["prompt"], "and now?")
        self.assertIn("(resumed)", "".join(event.get("content", "") for event in events if event["type"] == "token"))
