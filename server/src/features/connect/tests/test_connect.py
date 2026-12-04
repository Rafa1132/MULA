"""Mula Connect: device keys, the owner's switch, file sync, and a turn run by a helper.

The "helper" here is the test itself speaking the helper's HTTP API; no Claude Code, model or login."""
import asyncio
import base64
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
import httpx

from src.common import config
from src.features.auth import service as accounts
from src.features.claude_code import runner, service as claude_service
from src.features.cli_adapters import service as cli_service
from src.features.connect import files, jobs, lease
from src.main import app
from tests.support.acting import acting_as
from tests.support.account_fixture import AccountFixture
from tests.support.linked_agents import link_agent


def b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


class FileTests(unittest.TestCase):
    """The master copy's manifest and batch writes, on a plain temporary folder."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_the_manifest_lists_regular_files_only(self):
        (self.root / "notes").mkdir()
        (self.root / "notes" / "a.md").write_text("hi")
        (self.root / ".git").mkdir()
        (self.root / ".git" / "HEAD").write_text("ref")
        (self.root / "node_modules").mkdir()
        (self.root / "node_modules" / "x.js").write_text("x")
        (self.root / "link.md").symlink_to(self.root / "notes" / "a.md")
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        (self.root / "elsewhere").symlink_to(outside.name)
        (Path(outside.name) / "secret").write_text("no")
        listing = files.manifest(self.root)
        self.assertEqual([entry["path"] for entry in listing["files"]], ["notes/a.md"])
        self.assertEqual(listing["files"][0]["size"], 2)

    def test_the_version_follows_the_content(self):
        (self.root / "a.md").write_text("one")
        first = files.manifest(self.root)["version"]
        self.assertEqual(files.manifest(self.root)["version"], first, "same files, same version")
        (self.root / "a.md").write_text("two")
        self.assertNotEqual(files.manifest(self.root)["version"], first)

    def test_changes_apply_against_the_current_version_only(self):
        (self.root / "a.md").write_text("one")
        (self.root / "old.md").write_text("bye")
        base = files.manifest(self.root)["version"]
        after = files.apply_changes(self.root, base, [{"path": "new/b.md", "content_b64": b64("made")}], ["old.md"])
        self.assertEqual((self.root / "new" / "b.md").read_text(), "made")
        self.assertFalse((self.root / "old.md").exists())
        self.assertEqual([entry["path"] for entry in after["files"]], ["a.md", "new/b.md"])
        with self.assertRaises(HTTPException) as stale:
            files.apply_changes(self.root, base, [{"path": "a.md", "content_b64": b64("lost")}], [])
        self.assertEqual(stale.exception.status_code, 409, "someone changed the files since")
        self.assertEqual((self.root / "a.md").read_text(), "one")
        self.assertEqual([name for name in os.listdir(self.root) if name.startswith(".mula-connect-")], [], "no staging files left")

    def test_paths_outside_the_project_are_refused(self):
        base = files.manifest(self.root)["version"]
        for path in ("../escape.md", "/etc/passwd", "a/../../b", "a\\b", "", ".git/config", "a//b"):
            with self.assertRaises(HTTPException, msg=path) as refused:
                files.apply_changes(self.root, base, [{"path": path, "content_b64": b64("x")}], [])
            self.assertEqual(refused.exception.status_code, 422, path)
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        (self.root / "linked").symlink_to(outside.name)
        with self.assertRaises(HTTPException) as linked:
            files.apply_changes(self.root, base, [{"path": "linked/x.md", "content_b64": b64("x")}], [])
        self.assertEqual(linked.exception.status_code, 409)
        self.assertEqual(os.listdir(outside.name), [], "nothing was written through the link")

    def test_a_bad_batch_writes_nothing(self):
        base = files.manifest(self.root)["version"]
        with self.assertRaises(HTTPException):
            files.apply_changes(self.root, base, [{"path": "ok.md", "content_b64": b64("x")}, {"path": "bad.md", "content_b64": "%%%"}], [])
        self.assertFalse((self.root / "ok.md").exists(), "checked before anything is written")


class QueueTests(unittest.IsolatedAsyncioTestCase):
    """The job queue alone: no database, HTTP or helper."""

    def tearDown(self):
        jobs.HELPERS.clear()

    async def test_a_helper_that_quit_mid_poll_never_takes_the_job(self):
        """The live-test bug: a stopped helper's open poll swallowed the next job."""
        turn = SimpleNamespace(finished=False, released=False, picked_up=False, job={"id": "j1"}, heard=lambda: None)
        jobs.helper_for("a1").jobs.put_nowait(turn)

        async def gone():
            return False

        async def here():
            return True

        self.assertIsNone(await jobs.next_job("a1", gone))
        self.assertFalse(turn.picked_up)
        self.assertEqual(await jobs.next_job("a1", here), {"id": "j1"}, "the next helper that polls gets it")
        self.assertTrue(turn.picked_up)


class ConnectCase(AccountFixture):
    def setUp(self):
        super().setUp()
        for patcher in (patch.object(cli_service, "DATA_DIR", self.data_dir),):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(runner.LIVE.clear)
        self.addCleanup(jobs.HELPERS.clear)
        self.addCleanup(jobs.JOBS.clear)
        # Sends in a Connect project need a chosen coding agent (agents.py) and, for Claude, its login
        # linked to the account (linking.py); these tests are about Claude.
        self.pick_agent(self.account["id"], "claude")
        link_agent(self.account["id"], "claude")

    def pick_agent(self, account_id, agent):
        # Set-up outside a request: on the system login, as row-level rules expect.
        with accounts.system_database() as db:
            db.execute("UPDATE accounts SET coding_agent = %s WHERE id = %s", (agent, account_id))

    def new_key(self, client=None, label="My laptop"):
        response = (client or self.client).post("/api/connect/keys", json={"label": label})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def lease_rows(self):
        with accounts.database() as db:
            return db.execute("SELECT job_id FROM project_leases").fetchall()

    def device_headers(self, secret):
        return {"Authorization": f"Bearer {secret}", "X-Mula-Project": self.project["id"]}

    def switch_on(self):
        response = self.client.patch("/api/project/connect", json={"enabled": True})
        self.assertEqual(response.status_code, 200, response.text)

    def teammate(self, username, role):
        client = TestClient(app)
        account, _ = self.switch_to_new_account(username, client)
        with accounts.database() as db:
            db.execute("INSERT INTO project_members (project_id, account_id, role) VALUES (%s, %s, %s)", (self.project["id"], account["id"], role))
        client.headers["X-Mula-Project"] = self.project["id"]
        self.pick_agent(account["id"], "claude")
        link_agent(account["id"], "claude")
        return client, account


class KeyTests(ConnectCase, unittest.TestCase):
    def test_a_key_is_shown_once_and_acts_only_as_its_account(self):
        made = self.new_key(label="  Sari's   laptop ")
        self.assertTrue(made["secret"].startswith("mula_connect_"))
        self.assertEqual(made["key"]["label"], "Sari's laptop")
        listing = self.client.get("/api/connect/keys").json()
        self.assertNotIn(made["secret"], json.dumps(listing), "the list never shows the key again")
        self.assertEqual(listing["online"], False)
        self.assertEqual(listing["server"], "http://127.0.0.1:8000")
        with patch.object(config, "MULA_PUBLIC_URL", "https://mula.example.com"):
            self.assertEqual(self.client.get("/api/connect/keys").json()["server"], "https://mula.example.com",
                             "the helper is told the hosted address once there is one")
        helper = TestClient(app)
        me = helper.get("/api/connect/me", headers={"Authorization": f"Bearer {made['secret']}"})
        self.assertEqual(me.json(), {"username": "owner"})
        # A device key is not a web sign-in.
        self.assertEqual(helper.get("/api/projects", headers={"Authorization": f"Bearer {made['secret']}"}).status_code, 401)

    def test_a_revoked_or_wrong_key_is_refused_the_same_way(self):
        made = self.new_key()
        helper = TestClient(app)
        self.assertEqual(self.client.delete(f"/api/connect/keys/{made['key']['id']}").status_code, 200)
        for header in (f"Bearer {made['secret']}", "Bearer mula_connect_nope", "Basic abc", ""):
            response = helper.get("/api/connect/me", headers={"Authorization": header})
            self.assertEqual(response.status_code, 401, header)
            self.assertEqual(response.json()["detail"], "This Mula Connect key isn't valid. Make a new one in Settings.")

    def test_keys_are_limited_per_account(self):
        with patch("src.features.connect.keys.MAX_ACTIVE_KEYS", 2):
            self.new_key(label="one")
            self.new_key(label="two")
            self.assertEqual(self.client.post("/api/connect/keys", json={"label": "three"}).status_code, 409)
        self.assertEqual(self.client.post("/api/connect/keys", json={"label": "   "}).status_code, 422)


class ProjectSyncTests(ConnectCase, unittest.TestCase):
    def test_only_the_owner_switches_connect_on(self):
        editor, _ = self.teammate("sari", "editor")
        self.assertEqual(editor.patch("/api/project/connect", json={"enabled": True}).status_code, 403)
        self.assertEqual(self.client.get("/api/project/connect").json()["enabled"], False)
        self.switch_on()
        self.assertEqual(editor.get("/api/project/connect").json()["enabled"], True)

    def test_a_helper_syncs_only_projects_with_connect_on_that_its_person_is_on(self):
        folder = claude_service.working_folder(self.project["id"])
        (folder / "brief.md").write_text("Make a card")
        secret = self.new_key()["secret"]
        helper = TestClient(app)
        self.assertEqual(helper.get("/api/connect/files/manifest", headers=self.device_headers(secret)).status_code, 404, "Connect is off")
        self.switch_on()
        listing = helper.get("/api/connect/files/manifest", headers=self.device_headers(secret)).json()
        self.assertIn("brief.md", [entry["path"] for entry in listing["files"]])
        content = helper.get("/api/connect/files/content", params={"path": "brief.md"}, headers=self.device_headers(secret))
        self.assertEqual(content.content, b"Make a card")
        self.assertEqual(helper.get("/api/connect/files/content", params={"path": "../x"}, headers=self.device_headers(secret)).status_code, 422)
        # Someone who isn't on the project can't sync it, with their own valid key.
        stranger = TestClient(app)
        self.switch_to_new_account("budi", stranger)
        stranger_secret = self.new_key(stranger)["secret"]
        self.assertEqual(helper.get("/api/connect/files/manifest", headers=self.device_headers(stranger_secret)).status_code, 404)

    def test_files_can_only_be_uploaded_during_your_own_turn(self):
        self.switch_on()
        secret = self.new_key()["secret"]
        helper = TestClient(app)
        base = helper.get("/api/connect/files/manifest", headers=self.device_headers(secret)).json()["version"]
        refused = helper.post("/api/connect/files/changes", headers=self.device_headers(secret),
                              json={"base_version": base, "put": [{"path": "x.md", "content_b64": b64("x")}], "delete": []})
        self.assertEqual(refused.status_code, 409)
        self.assertFalse((claude_service.working_folder(self.project["id"]) / "x.md").exists())

    def test_sending_with_connect_on_needs_your_helper_and_saves_nothing_without_it(self):
        self.switch_on()
        response = self.client.post("/api/agents/operator/chat", json={"message": "hello", "stream": True})
        self.assertEqual(response.status_code, 409)
        self.assertIn("Open Mula Connect", response.json()["detail"])
        self.assertEqual(self.client.get("/api/chats").json()["chats"], [])


class LeaseTests(ConnectCase, unittest.TestCase):
    def test_one_job_changes_a_project_at_a_time(self):
        _, sari = self.teammate("sari", "editor")
        with acting_as(self.account["id"]):
            lease.acquire(self.project["id"], self.account["id"], "job-a")
            lease.acquire(self.project["id"], self.account["id"], "job-a")  # a retry is fine
        # Sari's send asks; she shares the project, so she sees who holds it.
        with acting_as(sari["id"]), self.assertRaises(HTTPException) as busy:
            lease.acquire(self.project["id"], sari["id"], "job-b")
        self.assertEqual(busy.exception.status_code, 409)
        self.assertIn("owner is changing", busy.exception.detail)
        lease.release(self.project["id"], "job-a")
        lease.acquire(self.project["id"], sari["id"], "job-b")
        self.assertTrue(lease.holds(self.project["id"], "job-b"))

    def test_an_older_job_ending_never_frees_the_running_one(self):
        """The live-test bug: the same person and chat, an old job closing late."""
        lease.acquire(self.project["id"], self.account["id"], "old-job")
        lease.release(self.project["id"], "old-job")
        lease.acquire(self.project["id"], self.account["id"], "new-job")
        lease.release(self.project["id"], "old-job")
        self.assertTrue(lease.holds(self.project["id"], "new-job"))

    def test_a_lapsed_lease_is_taken_back_unless_someone_else_took_it(self):
        _, sari = self.teammate("sari", "editor")
        lease.acquire(self.project["id"], self.account["id"], "job-a")
        with accounts.database() as db:
            db.execute("UPDATE project_leases SET expires_at = now() - interval '1 second'")
        self.assertFalse(lease.holds(self.project["id"], "job-a"))
        self.assertTrue(lease.renew(self.project["id"], self.account["id"], "job-a"), "still free: taken back")
        with accounts.database() as db:
            db.execute("UPDATE project_leases SET expires_at = now() - interval '1 second'")
        lease.acquire(self.project["id"], sari["id"], "job-b")
        self.assertFalse(lease.renew(self.project["id"], self.account["id"], "job-a"), "Sari has it now")


class RemoteTurnTests(ConnectCase, unittest.IsolatedAsyncioTestCase):
    """A whole turn on one event loop: the page's send and the helper's calls run side by side."""

    async def asyncSetUp(self):
        self.switch_on()
        self.secret = self.new_key()["secret"]
        transport = httpx.ASGITransport(app=app)
        # The signed-in page: the session cookie from the fixture's sign-up, sent as a header.
        cookie = "; ".join(f"{name}={value}" for name, value in self.client.cookies.items())
        self.page = httpx.AsyncClient(transport=transport, base_url="http://test",
                                      headers={"X-Mula-Project": self.project["id"], "Cookie": cookie})
        self.helper = httpx.AsyncClient(transport=transport, base_url="http://test", headers=self.device_headers(self.secret))
        self.addAsyncCleanup(self.page.aclose)
        self.addAsyncCleanup(self.helper.aclose)

    async def picked_up_job(self, message="hello", mode="acceptEdits"):
        """The helper is polling; the page sends; the helper receives the job."""
        poll = asyncio.ensure_future(self.helper.get("/api/connect/jobs"))
        await asyncio.sleep(0.05)
        send = asyncio.ensure_future(self.page.post("/api/agents/operator/chat",
                                                    json={"message": message, "stream": True, "permission_mode": mode}))
        job = (await asyncio.wait_for(poll, 5)).json()["job"]
        self.assertIsNotNone(job)
        return job, send

    async def post(self, job, *events):
        response = await self.helper.post(f"/api/connect/jobs/{job['id']}/events", json={"events": list(events)})
        self.assertEqual(response.status_code, 204, response.text)

    async def test_the_senders_helper_runs_the_turn_and_uploads_what_changed(self):
        job, send = await self.picked_up_job("write a note")
        self.assertEqual((job["message"], job["mode"], job["push_files"], job["resume"]), ("write a note", "acceptEdits", True, False))
        await self.post(job, {"type": "init", "session_id": job["session_id"]}, {"type": "token", "content": "Done."})
        base = (await self.helper.get("/api/connect/files/manifest")).json()["version"]
        changed = await self.helper.post("/api/connect/files/changes",
                                         json={"base_version": base, "put": [{"path": "note.md", "content_b64": b64("Thanks!")}], "delete": []})
        self.assertEqual(changed.status_code, 200, changed.text)
        await self.post(job, {"type": "result", "turns": 1, "tokens": None, "denied_tools": []})
        saved_session = await self.helper.put(f"/api/connect/sessions/{job['chat_id']}", content=b'{"cwd":"/x"}\n')
        self.assertEqual(saved_session.status_code, 204, saved_session.text)
        self.assertEqual((await self.helper.post(f"/api/connect/jobs/{job['id']}/finish")).status_code, 204)
        response = await asyncio.wait_for(send, 5)
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual([event["type"] for event in events], ["session", "init", "token", "result", "done"])
        self.assertEqual((claude_service.working_folder(self.project["id"]) / "note.md").read_text(), "Thanks!")
        saved = (await self.page.get(f"/api/chats/{job['chat_id']}")).json()["messages"]
        self.assertEqual([(message["role"], message["text"]) for message in saved], [("user", "write a note"), ("assistant", "Done.")])
        self.assertEqual(self.lease_rows(), [], "the project is free again")
        # The next helper gets the session back to resume the chat.
        self.assertEqual((await self.helper.get(f"/api/connect/sessions/{job['chat_id']}")).content, b'{"cwd":"/x"}\n')

    async def test_prompts_go_to_the_helper_and_only_the_sender_answers(self):
        job, send = await self.picked_up_job()
        await self.post(job, {"type": "permission_request", "request_id": "r1", "tool": "Bash", "summary": "ls",
                              "tool_use_id": "t1", "input": {"command": "ls"}, "raw_input": {"command": "ls"}})
        editor, _ = self.teammate("sari", "editor")
        other = await asyncio.to_thread(editor.post, f"/api/claude/chats/{job['chat_id']}/permissions/r1", json={"allow": True})
        self.assertEqual(other.status_code, 403, "Sari's Allow can't run a command on the owner's computer")
        answered = await self.page.post(f"/api/claude/chats/{job['chat_id']}/permissions/r1", json={"allow": True})
        self.assertEqual(answered.status_code, 204, answered.text)
        commands = (await self.helper.get(f"/api/connect/jobs/{job['id']}/commands")).json()["commands"]
        self.assertEqual(commands, [{"type": "answer", "request_id": "r1", "allow": True}])
        await self.post(job, {"type": "result", "turns": 1, "tokens": None, "denied_tools": []})
        await self.helper.post(f"/api/connect/jobs/{job['id']}/finish")
        events = [json.loads(line) for line in (await asyncio.wait_for(send, 5)).text.splitlines()]
        request = next(event for event in events if event["type"] == "permission_request")
        self.assertNotIn("raw_input", request, "the raw input stays on the helper")
        self.assertIn("permission_answered", [event["type"] for event in events])

    async def test_a_second_change_waits_while_the_project_is_leased(self):
        job, send = await self.picked_up_job()
        editor, _ = self.teammate("sari", "editor")
        sari_secret = self.new_key(editor)["secret"]
        sari_helper = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                        headers={"Authorization": f"Bearer {sari_secret}", "X-Mula-Project": self.project["id"]})
        self.addAsyncCleanup(sari_helper.aclose)
        sari_poll = asyncio.ensure_future(sari_helper.get("/api/connect/jobs"))
        await asyncio.sleep(0.05)
        busy = await asyncio.to_thread(editor.post, "/api/agents/operator/chat", json={"message": "me too", "stream": True, "permission_mode": "acceptEdits"})
        self.assertEqual(busy.status_code, 409)
        self.assertIn("owner is changing", busy.json()["detail"])
        chats = (await asyncio.to_thread(editor.get, "/api/chats")).json()["chats"]
        self.assertEqual(len(chats), 1, "the refused send saved no chat of its own")
        sari_poll.cancel()
        await self.post(job, {"type": "result", "turns": 1, "tokens": None, "denied_tools": []})
        await self.helper.post(f"/api/connect/jobs/{job['id']}/finish")
        await asyncio.wait_for(send, 5)

    async def test_a_long_turn_keeps_its_lease_while_the_helper_is_there(self):
        with patch.object(lease, "LEASE_SECONDS", 1), patch.object(jobs, "POLL_SECONDS", 0.3):
            job, send = await self.picked_up_job()
            for _ in range(8):
                await self.helper.get(f"/api/connect/jobs/{job['id']}/commands")
            self.assertTrue(lease.holds(self.project["id"], job["id"]), "renewed by the helper's polls past the lease time")
            await self.post(job, {"type": "result", "turns": 1, "tokens": None, "denied_tools": []})
            await self.helper.post(f"/api/connect/jobs/{job['id']}/finish")
            await asyncio.wait_for(send, 5)

    async def test_a_plan_turn_takes_no_lease_and_events_are_checked(self):
        job, send = await self.picked_up_job(mode="plan")
        self.assertFalse(job["push_files"])
        self.assertEqual(self.lease_rows(), [])
        bad = await self.helper.post(f"/api/connect/jobs/{job['id']}/events", json={"events": [{"type": "token"}]})
        self.assertEqual(bad.status_code, 422, "a token needs its content")
        unknown = await self.helper.post(f"/api/connect/jobs/{job['id']}/events", json={"events": [{"type": "shell", "content": "x"}]})
        self.assertEqual(unknown.status_code, 422)
        await self.helper.post(f"/api/connect/jobs/{job['id']}/finish")
        events = [json.loads(line) for line in (await asyncio.wait_for(send, 5)).text.splitlines()]
        self.assertEqual(events[-1]["type"], "error", "finishing without a result says so")

    async def test_a_job_nobody_picks_up_fails_instead_of_hanging(self):
        with patch.object(jobs, "PICKUP_SECONDS", 0.1), patch.object(jobs, "WATCH_SECONDS", 0.05):
            # The helper polled a moment ago, then stopped polling.
            jobs.helper_for(self.account["id"]).last_seen = time.monotonic()
            response = await asyncio.wait_for(self.page.post("/api/agents/operator/chat", json={"message": "hi", "stream": True}), 5)
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("didn't pick up", events[-1]["detail"])
        self.assertEqual(jobs.JOBS, {})
