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
from src.features.connect import jobs
from src.main import app
from tests.support.account_fixture import AccountFixture

SCRIPT = Path(__file__).resolve().parents[4] / "scripts" / "mula_connect.py"
spec = importlib.util.spec_from_file_location("mula_connect", SCRIPT)
mula_connect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mula_connect)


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


class HelperTurnTests(AccountFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        for patcher in (patch.object(config, "MULA_CHAT_RUNTIME", "claude-code"), patch.object(cli_service, "DATA_DIR", self.data_dir),
                        patch.object(mula_connect, "runner", SimpleNamespace(begin=local_begin, Turn=runner.Turn)),
                        patch.object(Path, "home", lambda: self.data_dir / "home")):
            patcher.start()
            self.addCleanup(patcher.stop)
        install_fake_claude(self, self.data_dir)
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
