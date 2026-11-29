"""Coding agents (connect/agents.py) and the OpenRouter agent (connect/openrouter.py).

OpenRouter is a fake transport here: nothing reaches the network and no credit is spent."""
import json
import time
import unittest
from unittest.mock import patch

import httpx

from src.common import config
from src.features.auth import service as accounts
from src.features.claude_code import runner
from src.features.connect import chat_models, jobs, openrouter, routes
from src.features.connect.tests.test_connect import ConnectCase


def sse(*chunks) -> bytes:
    lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
    lines.insert(0, ": OPENROUTER PROCESSING\n\n")
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode("utf-8")


def delta(text: str) -> dict:
    return {"choices": [{"delta": {"content": text}}]}


class FakeOpenRouter:
    """Answers each chat request with `body` and `status`, and remembers what was asked."""

    def __init__(self, body: bytes = b"", status: int = 200):
        self.body = body
        self.status = status
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, content=self.body, headers={"Content-Type": "text/event-stream"})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))


class AgentCase(ConnectCase):
    def setUp(self):
        super().setUp()
        self.switch_on()
        self.fake = FakeOpenRouter(sse(delta("Hi "), delta("there."), {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 3}}))
        for patcher in (patch.object(openrouter, "openrouter_key", return_value="sk-or-test"),
                        patch.object(openrouter, "openrouter_client", side_effect=self.fake.client),
                        patch.object(config, "MULA_OPENROUTER_AGENT", "on")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def send(self, message="hello", client=None, **fields):
        return (client or self.client).post("/api/agents/operator/chat", json={"message": message, "stream": True, **fields})

    def events(self, response):
        return [json.loads(line) for line in response.text.splitlines() if line.strip()]

    def choose(self, agent, client=None):
        return (client or self.client).put("/api/project/coding-agent", json={"agent": agent})


class ChoosingTests(AgentCase, unittest.TestCase):
    def test_the_picker_lists_four_agents_and_saves_the_choice_on_the_account(self):
        self.pick_agent(self.account["id"], None)
        view = self.client.get("/api/project/coding-agent").json()
        self.assertIsNone(view["agent"])
        by_id = {choice["id"]: choice for choice in view["choices"]}
        self.assertEqual(list(by_id), ["claude", "codex", "local", "openrouter"])
        self.assertEqual((by_id["claude"]["label"], by_id["codex"]["label"]), ("Claude", "ChatGPT"))
        self.assertTrue(by_id["claude"]["available"])
        self.assertTrue(by_id["openrouter"]["available"], "the owner may always use their own credit")
        self.assertFalse(by_id["codex"]["available"], "ChatGPT needs its login linked first")
        self.assertEqual(by_id["codex"]["reason"], "Add ChatGPT in Settings → Coding agents first.")
        self.assertEqual(self.choose("openrouter").json()["agent"], "openrouter")
        self.assertEqual(self.client.get("/api/project/coding-agent").json()["agent"], "openrouter")

    def test_unknown_agents_are_refused(self):
        self.assertEqual(self.choose("gemini").status_code, 422)
        self.assertEqual(self.client.get("/api/project/coding-agent").json()["agent"], "claude", "unchanged")

    def test_a_send_without_a_chosen_agent_asks_for_one_and_saves_nothing(self):
        self.pick_agent(self.account["id"], None)
        response = self.send()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"], "Choose your coding agent first.")
        self.assertEqual(self.client.get("/api/chats").json()["chats"], [])

    def test_with_the_server_switch_off_nobody_can_pick_openrouter(self):
        with patch.object(config, "MULA_OPENROUTER_AGENT", "off"):
            self.assertEqual(self.choose("openrouter").status_code, 409)
        with patch.object(openrouter, "openrouter_key", return_value=""):
            self.assertEqual(self.choose("openrouter").status_code, 409)


class OwnerPermissionTests(AgentCase, unittest.TestCase):
    def test_a_teammate_needs_the_owners_permission_and_losing_it_stops_their_sends(self):
        sari, account = self.teammate("sari", "editor")
        refused = self.choose("openrouter", sari)
        self.assertEqual(refused.status_code, 409)
        self.assertIn("Ask the project owner", refused.json()["detail"])
        self.assertEqual(sari.patch(f"/api/project/members/{account['id']}", json={"openrouter_allowed": True}).status_code, 403, "owner only")
        allowed = self.client.patch(f"/api/project/members/{account['id']}", json={"openrouter_allowed": True})
        self.assertEqual(allowed.status_code, 200, allowed.text)
        self.assertTrue(allowed.json()["openrouter_allowed"])
        listed = {member["username"]: member for member in self.client.get("/api/project/members").json()["members"]}
        self.assertTrue(listed["sari"]["openrouter_allowed"])
        self.assertEqual(self.choose("openrouter", sari).status_code, 200)
        self.assertEqual(self.send(client=sari).status_code, 200)
        self.client.patch(f"/api/project/members/{account['id']}", json={"openrouter_allowed": False})
        stopped = self.send(client=sari)
        self.assertEqual(stopped.status_code, 409)
        self.assertIn("pick another coding agent", stopped.json()["detail"])

    def test_the_owners_own_permission_cant_be_changed_and_a_patch_needs_a_field(self):
        response = self.client.patch(f"/api/project/members/{self.account['id']}", json={"openrouter_allowed": False})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.patch(f"/api/project/members/{self.account['id']}", json={}).status_code, 422)


class OpenRouterSendTests(AgentCase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.pick_agent(self.account["id"], "openrouter")

    def test_qwen_answers_and_the_reply_says_so(self):
        response = self.send("What is ICM?")
        self.assertEqual(response.status_code, 200, response.text)
        events = self.events(response)
        kinds = [event["type"] for event in events]
        self.assertEqual(kinds[:2], ["session", "answered_by"])
        self.assertEqual("".join(event["content"] for event in events if event["type"] == "token"), "Hi there.")
        result = [event for event in events if event["type"] == "result"][0]
        self.assertEqual(result["tokens"], {"input": 12, "output": 3})
        self.assertIn("done", kinds)
        user, reply = accounts.history_for_chat(events[0]["chat_id"])
        self.assertEqual((user["role"], user["text"]), ("user", "What is ICM?"))
        self.assertEqual(reply["text"], "Hi there.")
        self.assertEqual(reply["note"], openrouter.NOTE)
        self.assertEqual(runner.LIVE, {}, "the chat is free again")

    def test_it_needs_no_helper_online(self):
        # No helper ever polled in this test, so a Claude send would be refused.
        self.assertEqual(self.send().status_code, 200)

    def test_the_request_uses_the_qwen_brain_pinned_to_its_host_with_the_servers_key(self):
        chat_id = self.events(self.send("My name is Rafa."))[0]["chat_id"]
        self.send("What's my name?", chat_id=chat_id)
        request = self.fake.requests[-1]
        self.assertEqual(str(request.url), openrouter.OPENROUTER_CHAT_URL)
        self.assertEqual(request.headers["Authorization"], "Bearer sk-or-test")
        body = json.loads(request.content)
        self.assertEqual(body["model"], "qwen/qwen3.8-27b")
        self.assertEqual(body["provider"], {"only": ["chutes"], "allow_fallbacks": False})
        self.assertEqual(body["max_tokens"], openrouter.MAX_REPLY_TOKENS)
        self.assertTrue(body["stream"])
        self.assertEqual([message["role"] for message in body["messages"]], ["system", "user", "assistant", "user"],
                         "the chat's earlier messages come along")
        self.assertIn("can't see the project's files", body["messages"][0]["content"])
        self.assertTrue(body["messages"][1]["content"].endswith("My name is Rafa."))
        self.assertEqual(body["messages"][-1]["content"], "What's my name?")

    def test_an_openrouter_refusal_is_shown_and_the_reply_marked_interrupted(self):
        self.fake.status = 402
        events = self.events(self.send())
        error = [event for event in events if event["type"] == "error"][0]
        self.assertIn("credit has run out", error["detail"])
        reply = accounts.history_for_chat(events[0]["chat_id"])[-1]
        self.assertTrue(reply["note"].startswith("Reply interrupted."))

    def test_workspace_runs_need_an_agent_on_your_computer(self):
        response = self.send(workspace="report", kind="run")
        self.assertEqual(response.status_code, 409)
        self.assertIn("coding agent on your computer", response.json()["detail"])
        self.assertEqual(self.fake.requests, [])


class LocalAgentTests(AgentCase, unittest.TestCase):
    def test_local_is_offered_and_a_send_needs_ollama_on_your_computer(self):
        by_id = {choice["id"]: choice for choice in self.client.get("/api/project/coding-agent").json()["choices"]}
        self.assertTrue(by_id["local"]["available"])
        self.assertEqual(self.choose("local").status_code, 200)
        # The helper is online but said it can only run Claude Code.
        jobs.helper_for(self.account["id"]).last_seen = time.monotonic()
        response = self.send()
        self.assertEqual(response.status_code, 409)
        self.assertIn("Ollama isn't running", response.json()["detail"])
        self.assertEqual(self.client.get("/api/chats").json()["chats"], [], "nothing saved")

    def test_workspace_runs_need_claude(self):
        self.pick_agent(self.account["id"], "local")
        response = self.send(workspace="report", kind="run")
        self.assertEqual(response.status_code, 409)

    def test_the_helper_names_only_agents_mula_knows(self):
        self.assertEqual(routes.helper_agents("claude, local,gemini,../x"), ("claude", "local"))
        self.assertEqual(routes.helper_agents("codex"), ("codex",))
        self.assertEqual(routes.helper_agents(""), ())
        self.assertIsNone(routes.helper_agents(None))


class PromptTests(unittest.TestCase):
    def test_older_messages_are_dropped_first_and_empty_ones_skipped(self):
        history = [{"role": "user", "text": "x" * 100, "author": "sari"},
                   {"role": "assistant", "text": "", "author": None},
                   {"role": "assistant", "text": "short answer", "author": None}]
        with patch.object(chat_models, "MAX_HISTORY_CHARS", 50):
            messages = chat_models.model_messages(history, "now", "rules")
        self.assertEqual([message["content"] for message in messages[1:]], ["short answer", "now"])
        messages = chat_models.model_messages(history, "now", "rules")
        self.assertEqual(messages[0], {"role": "system", "content": "rules"})
        self.assertEqual(messages[1]["content"], "sari: " + "x" * 100, "a teammate's message keeps their name")

    def test_thinking_and_keepalives_are_not_part_of_the_answer(self):
        self.assertIsNone(chat_models.parsed_chunk(": OPENROUTER PROCESSING"))
        self.assertIsNone(chat_models.parsed_chunk("data: [DONE]"))
        self.assertIsNone(chat_models.parsed_chunk("data: {not json"))
        chunk = chat_models.parsed_chunk('data: {"choices": [{"delta": {"reasoning": "hmm", "content": null}}]}')
        self.assertEqual(chat_models.chunk_text(chunk), "")


if __name__ == "__main__":
    unittest.main()
