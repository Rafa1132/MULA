"""The Claude Code chat over HTTP: turns, saved activity, resuming sessions, permission answers,
the working folder and the `/` menu. Uses the stand-in `claude`; no network, model or login."""

import asyncio
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from src.main import app
from src.common import config
from src.common.paths import PROJECT_ROOT
from src.features.auth import service as accounts
from src.features.claude_code import commands, runner, service
from src.features.claude_code.tests.test_runner import install_fake_claude
from src.features.cli_adapters import service as cli_service
from tests.support.account_fixture import AccountFixture


class ClaudeRouteCase(AccountFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        # DatabaseFixture already points cli_service.DATA_DIR at self.data_dir.
        runtime = patch.object(config, "MULA_CHAT_RUNTIME", "claude-code")
        runtime.start()
        self.addCleanup(runtime.stop)
        self.fake = install_fake_claude(self, self.data_dir)
        self.addCleanup(runner.LIVE.clear)
        commands.forget()
        self.addCleanup(commands.forget)

    def send(self, message, chat_id=None, **extra):
        body = {"message": message, "stream": True, **extra}
        if chat_id:
            body["chat_id"] = chat_id
        response = self.client.post("/api/agents/operator/chat", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return [json.loads(line) for line in response.text.splitlines()]

    def private_folder(self):
        return service.private_folder(self.project["id"])

    def seen(self, folder=None):
        return json.loads(((folder or self.private_folder()) / "seen.json").read_text())

    def member_client(self):
        """A second account that is a plain member (not the owner) of this project."""
        other = TestClient(app)
        response = other.post("/api/auth/signup", json={"username": "member", "password": "long-password-123"})
        self.assertEqual(response.status_code, 201, response.text)
        with accounts.database() as db:
            db.execute("INSERT INTO project_members (project_id, account_id, role) VALUES (%s, %s, 'member')", (self.project["id"], response.json()["id"]))
        other.headers["X-Mula-Project"] = self.project["id"]
        return other


class TurnRouteTests(ClaudeRouteCase):
    def test_a_streamed_turn_is_claude_codes_answer_and_is_saved_with_its_activity(self):
        events = self.send("hello")
        self.assertEqual([event["type"] for event in events], ["session", "init", "commands", "token", "token", "result", "done"])
        chat_id = events[0]["chat_id"]
        saved = self.client.get(f"/api/chats/{chat_id}").json()["messages"]
        self.assertEqual([(message["role"], message["text"]) for message in saved], [("user", "hello"), ("assistant", "Hello")])
        self.assertIsNone(saved[1]["note"])
        self.assertEqual([block["type"] for block in saved[1]["blocks"]], ["text", "result"])
        self.assertIsNone(saved[0]["blocks"])

    def test_the_chat_keeps_one_claude_session_and_resumes_it(self):
        chat_id = self.send("hello")[0]["chat_id"]
        first = self.seen()["argv"]
        session = first[first.index("--session-id") + 1]
        self.send("hello", chat_id=chat_id)
        second = self.seen()["argv"]
        self.assertEqual(second[second.index("--resume") + 1], session)
        self.assertNotIn("--session-id", second)
        # A different chat is a different session.
        other = self.send("hello")[0]["chat_id"]
        third = self.seen()["argv"]
        self.assertNotEqual(third[third.index("--session-id") + 1], session)
        self.assertNotEqual(other, chat_id)

    def test_a_failed_first_turn_does_not_pin_a_session_that_never_started(self):
        chat_id = self.send("noresult")[0]["chat_id"]
        self.assertFalse(service.session_for(chat_id)[1], "no session was stored, so the next turn starts one")
        self.send("hello", chat_id=chat_id)
        self.assertIn("--session-id", self.seen()["argv"])

    def test_slash_commands_reach_claude_untouched(self):
        events = self.send("/cost")
        self.assertEqual(next(event for event in events if event["type"] == "result")["local_command"], "cost")
        self.assertEqual("".join(event["content"] for event in events if event["type"] == "token"), "Usage: 42%")

    def test_clear_moves_the_chat_to_the_new_conversation(self):
        chat_id = self.send("hello")[0]["chat_id"]
        events = self.send("/clear", chat_id=chat_id)
        self.assertIn("reset", [event["type"] for event in events])
        self.assertEqual(service.session_for(chat_id), ("11111111-1111-4111-8111-111111111111", True))
        self.send("hello", chat_id=chat_id)
        argv = self.seen()["argv"]
        self.assertEqual(argv[argv.index("--resume") + 1], "11111111-1111-4111-8111-111111111111")

    def test_a_failed_turn_is_an_error_event_and_stays_interrupted(self):
        events = self.send("noresult")
        self.assertEqual(events[-1]["type"], "error")
        saved = self.client.get(f"/api/chats/{events[0]['chat_id']}").json()["messages"]
        self.assertEqual(saved[-1]["note"], "Reply interrupted.")

    def test_the_permission_mode_is_chosen_per_turn_and_bypass_is_not_a_choice(self):
        self.send("hello", permission_mode="acceptEdits")
        argv = self.seen()["argv"]
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "acceptEdits")
        for bad in ("bypassPermissions", "dontAsk", "x"):
            response = self.client.post("/api/agents/operator/chat", json={"message": "hello", "stream": True, "permission_mode": bad})
            self.assertEqual(response.status_code, 422, bad)

    def test_the_owner_can_choose_auto(self):
        self.send("hello", permission_mode="auto")
        argv = self.seen()["argv"]
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "auto")
        self.assertNotIn("bypassPermissions", argv)

    def test_a_member_talks_in_plan_only_and_a_refused_turn_saves_nothing(self):
        member = self.member_client()
        for mode in ("auto", "acceptEdits", "manual"):
            response = member.post("/api/agents/operator/chat", json={"message": "hello", "stream": True, "permission_mode": mode})
            self.assertEqual(response.status_code, 403, mode)
        self.assertEqual(self.client.get("/api/chats").json()["chats"], [])
        response = member.post("/api/agents/operator/chat", json={"message": "hello", "stream": True, "permission_mode": "plan"})
        self.assertEqual(response.status_code, 200, response.text)
        argv = self.seen()["argv"]
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "plan")

    def test_each_message_in_a_shared_chat_names_who_sent_it(self):
        chat_id = self.send("hello")[0]["chat_id"]
        member = self.member_client()
        response = member.post("/api/agents/operator/chat", json={"message": "and me", "stream": True, "permission_mode": "plan", "chat_id": chat_id})
        self.assertEqual(response.status_code, 200, response.text)
        saved = self.client.get(f"/api/chats/{chat_id}").json()
        self.assertEqual([(message["role"], message["author"]) for message in saved["messages"]],
                         [("user", "owner"), ("assistant", None), ("user", "member"), ("assistant", None)])
        self.assertIsNone(saved["answering"], "nobody is answering once the turns are done")

    def test_a_plain_turn_denies_permission_requests_because_nobody_can_answer(self):
        result = self.client.post("/api/agents/operator/chat", json={"message": "ask-write"}).json()
        self.assertEqual(result["reply"], "Done: deny")
        self.assertFalse((self.private_folder() / "note.txt").exists())
        saved = self.client.get(f"/api/chats/{result['chat_id']}").json()["messages"][1]["blocks"]
        tool = next(block for block in saved if block["type"] == "tool")
        self.assertEqual((tool["name"], tool["permission"]), ("Write", "denied"))
        self.assertTrue(tool["result"]["is_error"])
        self.assertNotIn("request_id", tool)

    def test_a_plain_turn_that_fails_is_an_http_error(self):
        self.assertEqual(self.client.post("/api/agents/operator/chat", json={"message": "noresult"}).status_code, 502)

    def test_a_chat_that_is_still_answering_refuses_a_second_message(self):
        chat_id = self.send("hello")[0]["chat_id"]
        folder = self.private_folder()
        async def hold():
            turn = await runner.begin(chat_id, cli_service.workspace_folder(self.project["id"]), folder, "slow", str(uuid4()), False)
            return turn
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        turn = loop.run_until_complete(hold())
        self.addCleanup(lambda: loop.run_until_complete(turn.cancel()))
        response = self.client.post("/api/agents/operator/chat", json={"message": "hello", "stream": True, "chat_id": chat_id})
        self.assertEqual(response.status_code, 409)


class AnswerRouteTests(ClaudeRouteCase):
    """Answers go to a live turn through the HTTP route. The turn is started directly, because the
    test client can't hold a response open while a second request arrives."""

    def setUp(self):
        super().setUp()
        self.loop = asyncio.new_event_loop()
        self.addCleanup(self.loop.close)
        self.chat_id = self.send("hello")[0]["chat_id"]

    def start_turn(self, message="ask-write", chat_id=None):
        turn = self.loop.run_until_complete(runner.begin(
            chat_id or self.chat_id, cli_service.workspace_folder(self.project["id"]), self.private_folder(), message, str(uuid4()), False))
        self.addCleanup(lambda: self.loop.run_until_complete(turn.cancel()))
        return turn

    def until(self, turn, kind):
        async def read():
            async for event in turn.events():
                if event["type"] == kind:
                    return event
        return self.loop.run_until_complete(asyncio.wait_for(read(), 10))

    def answer(self, request_id, allow, client=None, chat_id=None):
        return (client or self.client).post(f"/api/claude/chats/{chat_id or self.chat_id}/permissions/{request_id}", json={"allow": allow})

    def test_the_owner_can_allow_and_the_edit_happens(self):
        turn = self.start_turn()
        request = self.until(turn, "permission_request")
        self.assertEqual(self.answer(request["request_id"], True).status_code, 204)
        self.loop.run_until_complete(self.finish(turn))
        self.assertEqual((self.private_folder() / "note.txt").read_text(), "hi")

    def test_the_owner_can_deny_and_nothing_changes(self):
        turn = self.start_turn()
        request = self.until(turn, "permission_request")
        self.assertEqual(self.answer(request["request_id"], False).status_code, 204)
        self.loop.run_until_complete(self.finish(turn))
        self.assertFalse((self.private_folder() / "note.txt").exists())

    async def finish(self, turn):
        async for _ in turn.events():
            pass

    def test_a_member_may_not_answer(self):
        turn = self.start_turn()
        request = self.until(turn, "permission_request")
        member = self.member_client()
        self.assertEqual(self.answer(request["request_id"], True, client=member).status_code, 403)
        self.assertEqual(turn.pending.keys(), {request["request_id"]}, "a refused answer leaves the prompt waiting")

    def test_an_editor_may_answer(self):
        turn = self.start_turn()
        request = self.until(turn, "permission_request")
        editor = self.member_client()
        editor_id = [m["account_id"] for m in self.client.get("/api/project/members").json()["members"] if m["username"] == "member"][0]
        self.assertEqual(self.client.patch(f"/api/project/members/{editor_id}", json={"role": "editor"}).status_code, 200)
        self.assertEqual(self.answer(request["request_id"], True, client=editor).status_code, 204)
        self.loop.run_until_complete(self.finish(turn))
        self.assertEqual((self.private_folder() / "note.txt").read_text(), "hi")

    def test_a_prompt_is_answered_once_and_unknown_ones_are_refused(self):
        turn = self.start_turn()
        request = self.until(turn, "permission_request")
        self.assertEqual(self.answer("nope", True).status_code, 409)
        self.assertEqual(self.answer("bad!id", True).status_code, 409)
        self.assertEqual(self.answer(request["request_id"], False).status_code, 204)
        self.assertEqual(self.answer(request["request_id"], True).status_code, 409)

    def test_another_projects_or_a_finished_chat_is_not_answerable(self):
        other = self.client.post("/api/projects", json={"name": "Other"}).json()
        self.client.headers["X-Mula-Project"] = other["id"]
        self.assertEqual(self.answer("req-1", True).status_code, 404)
        self.client.headers["X-Mula-Project"] = self.project["id"]
        self.assertEqual(self.answer("req-1", True).status_code, 409, "no turn is running")
        self.assertEqual(self.answer("req-1", True, chat_id="not-a-chat").status_code, 404)

    def test_the_answer_body_is_strict(self):
        for body in ({}, {"allow": "yes"}, {"allow": True, "x": 1}):
            response = self.client.post(f"/api/claude/chats/{self.chat_id}/permissions/req-1", json=body)
            self.assertEqual(response.status_code, 422)

    def test_interrupt_stops_the_reply_and_keeps_the_chat(self):
        turn = self.start_turn("slow")
        self.until(turn, "token")
        self.assertEqual(self.client.post(f"/api/claude/chats/{self.chat_id}/interrupt").status_code, 204)
        result = self.until(turn, "result")
        self.assertEqual(result["subtype"], "error_during_execution")
        # Once the stream has ended nothing is running, so there is nothing to interrupt.
        self.loop.run_until_complete(self.finish(turn))
        self.assertEqual(self.client.post(f"/api/claude/chats/{self.chat_id}/interrupt").status_code, 409)


class DisconnectTests(ClaudeRouteCase):
    """A browser that leaves mid-reply, over a real connection, so Starlette does the cancelling."""

    def serve(self):
        import socket
        import threading
        import time
        import httpx
        import uvicorn
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"))
        threading.Thread(target=server.run, daemon=True).start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        self.addCleanup(lambda: setattr(server, "should_exit", True))
        client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30)
        self.addCleanup(client.close)
        self.assertEqual(client.post("/api/auth/signup", json={"username": "walker", "password": "long-password-123"}).status_code, 201)
        project = client.post("/api/projects", json={"name": "Walk"}).json()["id"]
        client.headers["X-Mula-Project"] = project
        return client, project

    def test_leaving_mid_reply_frees_the_chat_for_the_next_message(self):
        import json as jsonlib
        import time
        client, project = self.serve()
        with client.stream("POST", "/api/agents/operator/chat", json={"message": "slow", "stream": True}) as response:
            self.assertEqual(response.status_code, 200)
            lines = response.iter_lines()
            chat_id = jsonlib.loads(next(lines))["chat_id"]
            for line in lines:
                if '"token"' in line:
                    break
            self.assertIsNotNone(runner.live_turn(chat_id), "the reply is running")
        # The `with` has closed the connection: the page is gone.
        for _ in range(60):
            if runner.live_turn(chat_id) is None:
                break
            time.sleep(0.1)
        self.assertIsNone(runner.live_turn(chat_id), "the chat is free again")
        again = client.post("/api/agents/operator/chat", json={"message": "hello", "stream": True, "chat_id": chat_id})
        self.assertEqual(again.status_code, 200, again.text)
        self.assertIn('"result"', again.text)

    def test_leaving_while_a_prompt_waits_denies_it_and_frees_the_chat(self):
        import json as jsonlib
        import time
        client, project = self.serve()
        with client.stream("POST", "/api/agents/operator/chat", json={"message": "ask-write", "stream": True}) as response:
            lines = response.iter_lines()
            chat_id = jsonlib.loads(next(lines))["chat_id"]
            for line in lines:
                if '"permission_request"' in line:
                    break
        for _ in range(60):
            if runner.live_turn(chat_id) is None:
                break
            time.sleep(0.1)
        self.assertIsNone(runner.live_turn(chat_id))
        folder = service.private_folder(project)
        self.assertFalse((folder / "note.txt").exists(), "nobody approved the edit")
        again = client.post("/api/agents/operator/chat", json={"message": "hello", "stream": True, "chat_id": chat_id})
        self.assertEqual(again.status_code, 200)


class FolderAndCommandTests(ClaudeRouteCase):
    def test_chats_work_in_a_private_folder_by_default(self):
        view = self.client.get("/api/claude/folder").json()
        self.assertTrue(view["private"])
        self.assertEqual(view["role"], "owner")
        self.assertEqual(self.member_client().get("/api/claude/folder").json()["role"], "member")
        self.send("hello")
        self.assertEqual(Path(self.seen()["cwd"]).resolve(), Path(view["path"]).resolve())
        self.assertEqual(Path(view["path"]).parent.name, self.project["id"])

    def test_the_owner_can_pick_a_real_folder_and_go_back(self):
        chosen = (self.data_dir / "my-repo")
        chosen.mkdir()
        view = self.client.put("/api/claude/folder", json={"path": str(chosen)}).json()
        self.assertEqual((view["private"], Path(view["path"]).resolve()), (False, chosen.resolve()))
        self.send("hello")
        self.assertEqual(Path(self.seen(chosen)["cwd"]).resolve(), chosen.resolve())
        self.assertTrue(self.client.put("/api/claude/folder", json={"path": None}).json()["private"])
        self.send("hello")
        self.assertEqual(Path(self.seen()["cwd"]).resolve(), self.private_folder().resolve())

    def test_dangerous_or_unusable_folders_are_refused(self):
        file_path = self.data_dir / "a-file"
        file_path.write_text("x")
        for bad in ("/", str(Path.home()), str(PROJECT_ROOT), str(PROJECT_ROOT / ".runtime"), str(PROJECT_ROOT / ".runtime" / "hermes"),
                    "relative/path", "", "   ", str(self.data_dir / "missing"), str(file_path)):
            with self.subTest(path=bad):
                self.assertEqual(self.client.put("/api/claude/folder", json={"path": bad}).status_code, 422)
        self.assertTrue(self.client.get("/api/claude/folder").json()["private"])

    def test_only_the_owner_changes_the_folder_and_projects_are_separate(self):
        chosen = self.data_dir / "repo"
        chosen.mkdir()
        self.assertEqual(self.member_client().put("/api/claude/folder", json={"path": str(chosen)}).status_code, 403)
        self.client.put("/api/claude/folder", json={"path": str(chosen)})
        other = self.client.post("/api/projects", json={"name": "Other"}).json()
        self.client.headers["X-Mula-Project"] = other["id"]
        self.assertTrue(self.client.get("/api/claude/folder").json()["private"])

    def test_a_chosen_folder_that_disappears_is_an_error_not_a_fallback(self):
        chosen = self.data_dir / "gone-soon"
        chosen.mkdir()
        self.client.put("/api/claude/folder", json={"path": str(chosen)})
        chosen.rmdir()
        response = self.client.post("/api/agents/operator/chat", json={"message": "hello", "stream": True})
        self.assertEqual(response.status_code, 409)
        self.assertFalse(self.private_folder().joinpath("seen.json").exists(), "nothing ran in the private folder instead")

    def test_the_slash_menu_comes_from_claude_without_a_model_turn(self):
        menu = self.client.get("/api/claude/commands").json()
        self.assertEqual(menu["source"], "claude")
        self.assertEqual([command["name"] for command in menu["commands"]], ["cost"])
        self.assertTrue(menu["commands"][0]["available"])
        self.assertEqual(menu["permission_mode"], "default")
        self.assertNotIn("account", json.dumps(menu))
        self.assertNotIn("someone@example.com", json.dumps(menu))
        self.assertFalse((self.private_folder() / "child.pid").exists())

    def test_the_menu_falls_back_to_a_short_labelled_list(self):
        install_fake_claude(self, self.data_dir, binary="no-such-claude")
        menu = self.client.get("/api/claude/commands").json()
        self.assertEqual(menu["source"], "built-in")
        self.assertIn("compact", [command["name"] for command in menu["commands"]])

    def test_terminal_only_commands_are_marked_unavailable(self):
        marked = {command["name"]: command["available"] for command in commands.mark(
            [{"name": "help"}, {"name": "compact"}, {"name": "doctor"}, {"name": "my-own-command"}])}
        self.assertEqual(marked, {"help": False, "compact": True, "doctor": False, "my-own-command": True})


if __name__ == "__main__":
    unittest.main()
