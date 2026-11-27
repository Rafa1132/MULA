"""The Chats page's backend: many chats per project, created by their first message, with their own
history. Uses the stand-in CLI for answers; the hermes-mode test uses the stand-in gateway."""

import json
import unittest
from unittest.mock import patch

from src.main import app  # first: the app import settles the features' import order  # noqa: F401
from src.common import config
from src.features.cli_adapters import service as cli_service
from src.features.chats import service as chats
from src.features.claude_code import runner
from src.features.claude_code.tests.test_runner import install_fake_claude
from src.features.auth import service as accounts
from tests.support.account_fixture import AccountFixture
from tests.support.runtime_fixture import answer, gateway, stream_response


class TitleTests(unittest.TestCase):
    def test_title_is_the_first_message_on_one_line(self):
        self.assertEqual(chats.title_from("  Plan   my\nday  "), "Plan my day")

    def test_long_titles_are_cut_with_an_ellipsis(self):
        title = chats.title_from("word " * 40)
        self.assertLessEqual(len(title), chats.TITLE_CHARS)
        self.assertTrue(title.endswith("…"))

    def test_blank_text_gets_the_default_title(self):
        self.assertEqual(chats.title_from(" \n "), chats.DEFAULT_TITLE)


class ChatsTests(AccountFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        for patcher in (patch.object(config, "MULA_CHAT_RUNTIME", "claude-code"), patch.object(cli_service, "DATA_DIR", self.data_dir)):
            patcher.start()
            self.addCleanup(patcher.stop)
        install_fake_claude(self, self.data_dir)
        self.addCleanup(runner.LIVE.clear)

    def send(self, message, chat_id=None, client=None):
        body = {"message": message, "stream": True}
        if chat_id:
            body["chat_id"] = chat_id
        response = (client or self.client).post("/api/agents/operator/chat", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return [json.loads(line) for line in response.text.splitlines()]

    def test_a_new_project_has_no_chats_and_reports_the_mode(self):
        listing = self.client.get("/api/chats").json()
        self.assertEqual(listing, {"runtime": "claude-code", "chats": []})

    def test_the_first_message_creates_a_chat_titled_by_it(self):
        events = self.send("  Help me plan\nmy day ")
        chat_id = events[0]["chat_id"]
        listing = self.client.get("/api/chats").json()["chats"]
        self.assertEqual([(chat["id"], chat["title"], chat["message_count"]) for chat in listing], [(chat_id, "Help me plan my day", 2)])
        opened = self.client.get(f"/api/chats/{chat_id}").json()
        self.assertEqual(opened["title"], "Help me plan my day")
        self.assertEqual([message["role"] for message in opened["messages"]], ["user", "assistant"])

    def test_a_later_message_keeps_the_title_and_moves_the_chat_up(self):
        first = self.send("First chat")[0]["chat_id"]
        second = self.send("Second chat")[0]["chat_id"]
        self.assertEqual([chat["id"] for chat in self.client.get("/api/chats").json()["chats"]], [second, first])
        self.send("More in the first", chat_id=first)
        listing = self.client.get("/api/chats").json()["chats"]
        self.assertEqual([(chat["id"], chat["title"]) for chat in listing], [(first, "First chat"), (second, "Second chat")])
        self.assertEqual(listing[0]["message_count"], 4)

    def test_each_chat_has_its_own_claude_session(self):
        first = self.send("My shop is Mula Cafe")[0]["chat_id"]
        session = (self.data_dir / "workspaces" / self.project["id"] / "files" / "seen.json")
        first_argv = json.loads(session.read_text())["argv"]
        second = self.send("Different topic")[0]["chat_id"]
        second_argv = json.loads(session.read_text())["argv"]
        self.assertNotEqual(first, second)
        self.assertNotEqual(first_argv[first_argv.index("--session-id") + 1], second_argv[second_argv.index("--session-id") + 1])
        self.assertEqual([message["text"] for message in self.client.get(f"/api/chats/{second}").json()["messages"]][0], "Different topic")

    def test_another_projects_chat_is_not_found(self):
        chat_id = self.send("Private")[0]["chat_id"]
        other = self.client.post("/api/projects", json={"name": "Second business"}).json()
        self.client.headers["X-Mula-Project"] = other["id"]
        self.assertEqual(self.client.get(f"/api/chats/{chat_id}").status_code, 404)
        self.assertEqual(self.client.get("/api/chats").json()["chats"], [])
        refused = self.client.post("/api/agents/operator/chat", json={"message": "Hi", "stream": True, "chat_id": chat_id})
        self.assertEqual(refused.status_code, 404)
        # Nothing was saved to either project by the refused turn.
        self.client.headers["X-Mula-Project"] = self.project["id"]
        self.assertEqual(len(self.client.get(f"/api/chats/{chat_id}").json()["messages"]), 2)

    def test_malformed_chat_ids_are_refused(self):
        self.assertEqual(self.client.get("/api/chats/not-a-chat").status_code, 404)
        self.assertEqual(self.client.get("/api/chats/" + "f" * 32).status_code, 404)
        bad = self.client.post("/api/agents/operator/chat", json={"message": "Hi", "chat_id": "x' OR '1'='1"})
        self.assertEqual(bad.status_code, 422)

    def test_a_failed_turn_still_belongs_to_its_chat(self):
        events = self.send("noresult")
        self.assertEqual(events[-1]["type"], "error")
        opened = self.client.get(f"/api/chats/{events[0]['chat_id']}").json()
        self.assertEqual(opened["messages"][-1]["note"], "Reply interrupted.")

    def test_a_plain_turn_reports_its_chat(self):
        result = self.client.post("/api/agents/operator/chat", json={"message": "Hello"}).json()
        self.assertEqual(self.client.get(f"/api/chats/{result['chat_id']}").json()["title"], "Hello")

    def test_hermes_mode_ignores_chats(self):
        with patch.object(config, "MULA_CHAT_RUNTIME", "hermes"):
            with gateway(lambda request: stream_response(answer("Halo"))):
                result = self.client.post("/api/agents/operator/chat", json={"message": "Hello", "chat_id": "a" * 32}).json()
            self.assertIsNone(result["chat_id"])
            self.assertEqual(self.client.get("/api/chats").json(), {"runtime": "hermes", "chats": []})
        saved = accounts.history(self.project["id"])
        self.assertEqual(len(saved), 2)


if __name__ == "__main__":
    unittest.main()
