import os
import stat
import unittest

from fastapi.testclient import TestClient

from src.common import database
from src.features.orchestrator import user_file
from src.main import app
from tests.support.account_fixture import AccountFixture


class OnboardingTests(AccountFixture, unittest.TestCase):
    def user_md(self, account_id=None):
        if account_id is None:
            account_id = self.account["id"]
        return self.data_dir / "users" / account_id / "USER.md"

    def test_questions_one_at_a_time_written_to_user_md_as_they_go(self):
        state = self.client.get("/api/onboarding").json()
        self.assertEqual((state["status"], state["step"]), ("active", "assistant_name"))
        self.assertIn("Skip", state["greeting"])
        self.assertEqual([question["id"] for question in state["questions"]], ["assistant_name", "name", "business", "help", "style"])
        # Naming the assistant comes first, and never touches USER.md.
        state = self.client.post("/api/onboarding/answer", json={"step": "assistant_name", "answer": " Sari "}).json()
        self.assertEqual((state["step"], state["assistant_name"]), ("name", "Sari"))
        self.assertFalse(self.user_md().exists())
        state = self.client.post("/api/onboarding/answer", json={"step": "name", "answer": "  Rafa  "}).json()
        self.assertEqual(state["step"], "business")
        # Written straight away, owner-only, outside every project folder.
        path = self.user_md()
        self.assertIn("## Name\n\nRafa\n", path.read_text())
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(path.parent).st_mode), 0o700)
        self.assertEqual(self.client.post("/api/onboarding/skip", json={"step": "business"}).json()["step"], "help")
        self.client.post("/api/onboarding/answer", json={"step": "help", "answer": "Stock planning"})
        state = self.client.post("/api/onboarding/answer", json={"step": "style", "answer": "Short and direct"}).json()
        self.assertEqual(state["step"], "summary")
        self.assertEqual(state["about"], {"name": "Rafa", "business": None, "help": "Stock planning", "style": "Short and direct"})
        # The summary can be edited before it is accepted.
        edited = {"name": "Rafa", "business": "A coffee cart", "help": "Stock planning", "style": ""}
        state = self.client.post("/api/onboarding/summary", json={"about": edited}).json()
        self.assertEqual((state["step"], state["about"]["business"], state["about"]["style"]), ("personality", "A coffee cart", None))
        self.assertIn("## How to answer\n\n(not given)", path.read_text())
        state = self.client.post("/api/onboarding/personality", json={"tone": "neutral", "formality": "formal", "language": "id", "emoji": "none"}).json()
        self.assertEqual((state["status"], state["finished"]), ("done", "completed"))
        self.assertEqual(state["personality"]["language"], "id")
        # Finished: it doesn't run again unless restarted.
        self.assertEqual(self.client.get("/api/onboarding").json()["status"], "done")

    def test_a_step_is_answered_once_and_bad_answers_keep_the_question_open(self):
        self.client.post("/api/onboarding/skip", json={"step": "assistant_name"})
        self.client.post("/api/onboarding/answer", json={"step": "name", "answer": "Rafa"})
        # A double submit, or a second tab, can't answer a step that's already done.
        self.assertEqual(self.client.post("/api/onboarding/answer", json={"step": "name", "answer": "Again"}).status_code, 409)
        for refused in ("", "   ", "my password is hunter2", "PIN saya adalah 1234", "email me at rafa@example.com", "call +62 812 3456 7890",
                        "card 4111 1111 1111 1111", "x" * 301):
            response = self.client.post("/api/onboarding/answer", json={"step": "business", "answer": refused})
            self.assertEqual(response.status_code, 422, refused)
        self.assertEqual(self.client.get("/api/onboarding").json()["step"], "business")
        self.assertNotIn("hunter2", self.user_md().read_text())
        self.assertEqual(self.client.post("/api/onboarding/answer", json={"step": "nope", "answer": "x"}).status_code, 422)
        self.assertEqual(self.client.post("/api/onboarding/personality", json={"tone": "warm"}).status_code, 409)

    def test_skip_for_now_leaves_a_usable_workspace_and_settings_can_restart(self):
        self.client.post("/api/onboarding/skip", json={"step": "assistant_name"})
        self.client.post("/api/onboarding/answer", json={"step": "name", "answer": "Rafa"})
        state = self.client.post("/api/onboarding/skip-all").json()
        self.assertEqual((state["status"], state["finished"]), ("done", "skipped"))
        self.assertEqual(self.client.get("/api/workspace").status_code, 200)
        self.assertEqual(self.client.get("/api/chats").status_code, 200)
        # Restarting asks again from the first question; what USER.md has stays until it is replaced.
        state = self.client.post("/api/onboarding/restart").json()
        self.assertEqual((state["status"], state["step"], state["about"]["name"]), ("active", "assistant_name", "Rafa"))
        # Skipping the personality step still finishes, with the default personality.
        for step in ("assistant_name", "name", "business", "help", "style", "summary"):
            self.client.post("/api/onboarding/skip", json={"step": step})
        state = self.client.post("/api/onboarding/skip", json={"step": "personality"}).json()
        self.assertEqual((state["finished"], state["personality"]), ("completed", None))

    def test_settings_change_the_profile_and_the_personality(self):
        response = self.client.put("/api/orchestrator/profile", json={"name": "Rafa", "business": "Bakery"})
        self.assertEqual(response.json()["about"], {"name": "Rafa", "business": "Bakery", "help": None, "style": None})
        self.assertEqual(self.client.put("/api/orchestrator/profile", json={"name": "pin 123456 password: x"}).status_code, 422)
        self.assertEqual(self.client.put("/api/orchestrator/personality", json={"tone": "loud"}).status_code, 422)
        self.assertEqual(self.client.put("/api/orchestrator/personality", json={"extra": "x"}).status_code, 422)
        saved = self.client.put("/api/orchestrator/personality", json={"tone": "playful", "emoji": "some"}).json()
        self.assertEqual(saved["personality"], {"tone": "playful", "formality": "casual", "language": "en", "emoji": "some"})
        profile = self.client.get("/api/orchestrator/profile").json()
        self.assertEqual((profile["about"]["business"], profile["personality"]["tone"]), ("Bakery", "playful"))

    def test_another_account_never_sees_this_profile(self):
        self.client.put("/api/orchestrator/profile", json={"name": "Rafa", "business": "Bakery"})
        other = TestClient(app)
        other_account, _ = self.switch_to_new_account("teammate", other)
        self.assertEqual(other.get("/api/orchestrator/profile").json()["about"]["name"], None)
        self.assertEqual(other.get("/api/onboarding").json()["step"], "assistant_name")
        self.assertNotEqual(user_file.user_path(other_account["id"]), user_file.user_path(self.account["id"]))
        self.assertEqual(TestClient(app).get("/api/onboarding").status_code, 401)


if __name__ == "__main__":
    unittest.main()
