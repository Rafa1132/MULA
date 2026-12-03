"""The Board as Mula's own kanban: cards in PostgreSQL, four columns, and who each card is for.
No runtime, command line or model is involved anywhere."""

import asyncio
import unittest

from fastapi.testclient import TestClient

from src.main import app  # first: the app import settles the features' import order
from src.features.agents import service as agents
from src.features.agents import tools
from tests.support.account_fixture import AccountFixture


class BoardFixture(AccountFixture):
    def add(self, title="Restock rice", notes="Five sacks", assignee=None, **extra):
        body = {"title": title, "notes": notes, "assignee": assignee, **extra}
        response = self.client.post("/api/board/cards", json=body)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def add_teammate(self, username="ana"):
        """A second account, added to this project as an editor. Returns its account id."""
        other = TestClient(app)
        response = other.post("/api/auth/signup", json={"username": username, "password": "long-password-123"})
        self.assertEqual(response.status_code, 201, response.text)
        added = self.client.post("/api/project/members", json={"username": username, "role": "editor"})
        self.assertEqual(added.status_code, 201, added.text)
        return response.json()["id"], other

    def card(self, card_id):
        response = self.client.get(f"/api/board/cards/{card_id}")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()


class BoardTests(BoardFixture, unittest.TestCase):
    def test_requires_a_project(self):
        self.assertEqual(TestClient(app).get("/api/board").status_code, 401)
        client = TestClient(app, cookies=self.client.cookies)
        self.assertEqual(client.get("/api/board").status_code, 400)

    def test_an_empty_board_lists_its_columns_and_who_cards_can_go_to(self):
        board = self.client.get("/api/board").json()
        self.assertEqual(board["columns"], ["todo", "in_progress", "review", "done"])
        self.assertEqual(board["cards"], [])
        self.assertEqual(board["you"], self.account["id"])
        self.assertEqual(board["assignees"], [
            {"kind": "member", "id": self.account["id"], "name": "owner"},
            {"kind": "agent", "id": "operator", "name": "Operator"},
            {"kind": "agent", "id": "forecasting", "name": "Forecasting"},
        ])

    def test_new_cards_go_to_todo_and_record_who_made_them(self):
        card = self.add()
        self.assertTrue(card["id"].startswith("t_"))
        self.assertEqual((card["column"], card["assignee"], card["created_by"]), ("todo", None, "owner"))
        self.assertIsNone(card["started_at"])
        self.assertEqual(card["history"][0]["body"], "Created in To do.")
        self.assertEqual([c["id"] for c in self.client.get("/api/board").json()["cards"]], [card["id"]])

    def test_a_card_tracks_which_teammate_or_agent_should_work_on_it(self):
        ana, _ = self.add_teammate()
        card = self.add(assignee={"kind": "member", "id": ana})
        self.assertEqual(card["assignee"], {"kind": "member", "id": ana, "name": "ana", "current": True})
        self.assertEqual(card["history"][0]["body"], "Created in To do for ana.")
        moved = self.client.patch(f"/api/board/cards/{card['id']}", json={"assignee": {"kind": "agent", "id": "forecasting"}}).json()
        self.assertEqual(moved["assignee"], {"kind": "agent", "id": "forecasting", "name": "Forecasting", "current": True})
        cleared = self.client.patch(f"/api/board/cards/{card['id']}", json={"assignee": None}).json()
        self.assertIsNone(cleared["assignee"])
        self.assertEqual([entry["body"] for entry in cleared["history"]],
                         ["Created in To do for ana.", "Assigned to Forecasting.", "Unassigned."])

    def test_only_this_projects_people_and_agents_can_be_assigned(self):
        stranger = TestClient(app).post("/api/auth/signup", json={"username": "stranger", "password": "long-password-123"}).json()
        for assignee in ({"kind": "member", "id": stranger["id"]}, {"kind": "agent", "id": "customer_service"},
                         {"kind": "agent", "id": "inventory"}):
            with self.subTest(assignee=assignee):
                response = self.client.post("/api/board/cards", json={"title": "Card", "assignee": assignee})
                self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get("/api/board").json()["cards"], [])

    def test_a_teammate_who_leaves_stays_named_on_their_cards(self):
        ana, _ = self.add_teammate()
        card = self.add(assignee={"kind": "member", "id": ana})
        self.assertEqual(self.client.delete(f"/api/project/members/{ana}").status_code, 204)
        self.assertEqual(self.card(card["id"])["assignee"], {"kind": "member", "id": ana, "name": "ana", "current": False})
        names = [option["name"] for option in self.client.get("/api/board").json()["assignees"]]
        self.assertNotIn("ana", names)

    def test_moving_between_columns_keeps_start_and_done_times_honest(self):
        card = self.add()
        working = self.client.patch(f"/api/board/cards/{card['id']}", json={"column": "in_progress"}).json()
        self.assertEqual(working["column"], "in_progress")
        started = working["started_at"]
        self.assertIsNotNone(started)
        done = self.client.patch(f"/api/board/cards/{card['id']}", json={"column": "done"}).json()
        self.assertIsNotNone(done["completed_at"])
        self.assertEqual(done["started_at"], started)
        reopened = self.client.patch(f"/api/board/cards/{card['id']}", json={"column": "review"}).json()
        self.assertIsNone(reopened["completed_at"])
        self.assertEqual(reopened["started_at"], started)
        self.assertEqual([entry["body"] for entry in reopened["history"][1:]],
                         ["Moved from To do to In progress.", "Moved from In progress to Done.", "Moved from Done to Review."])

    def test_a_card_can_be_added_straight_into_another_column(self):
        card = self.add(column="done")
        self.assertEqual(card["column"], "done")
        self.assertIsNotNone(card["started_at"])
        self.assertIsNotNone(card["completed_at"])

    def test_unknown_columns_are_refused(self):
        card = self.add()
        self.assertEqual(self.client.patch(f"/api/board/cards/{card['id']}", json={"column": "working"}).status_code, 422)
        self.assertEqual(self.client.post("/api/board/cards", json={"title": "x", "column": "needs_you"}).status_code, 422)

    def test_teammates_share_the_board(self):
        ana, other = self.add_teammate()
        other.headers["X-Mula-Project"] = self.project["id"]
        card = self.add()
        moved = other.patch(f"/api/board/cards/{card['id']}", json={"column": "in_progress", "assignee": {"kind": "member", "id": ana}})
        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual([entry["author"] for entry in moved.json()["history"]], ["owner", "ana", "ana"])

    def test_another_project_never_sees_or_reaches_this_board(self):
        card = self.add()
        client = TestClient(app)
        self.switch_to_new_account("other", client)
        self.assertEqual(client.get("/api/board").json()["cards"], [])
        self.assertEqual(client.get(f"/api/board/cards/{card['id']}").status_code, 404)
        self.assertEqual(client.patch(f"/api/board/cards/{card['id']}", json={"column": "done"}).status_code, 404)
        self.assertEqual(client.post(f"/api/board/cards/{card['id']}/comments", json={"text": "hi"}).status_code, 404)
        self.assertEqual(client.post(f"/api/board/cards/{card['id']}/archive").status_code, 404)
        self.assertEqual(self.card(card["id"])["column"], "todo")

    def test_invalid_card_ids_are_not_found(self):
        for card_id in ("x_ae9b8693", "t_AE9B8693", "t_1"):
            with self.subTest(card_id=card_id):
                self.assertEqual(self.client.get(f"/api/board/cards/{card_id}").status_code, 404)

    def test_validation_never_echoes_card_text(self):
        response = self.client.post("/api/board/cards", json={"title": "secret supplier price " + "x" * 300})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("secret supplier", response.text)

    def test_comments_edits_and_archive(self):
        card = self.add()
        response = self.client.post(f"/api/board/cards/{card['id']}/comments", json={"text": "-1 sack; $(not a shell)"})
        self.assertEqual([(c["author"], c["body"]) for c in response.json()["comments"]], [("owner", "-1 sack; $(not a shell)")])
        changed = self.client.patch(f"/api/board/cards/{card['id']}", json={"title": "Restock rice now", "notes": "Ten sacks"}).json()
        self.assertEqual((changed["title"], changed["notes"]), ("Restock rice now", "Ten sacks"))
        self.assertEqual(changed["history"][-1]["body"], "Edited the title and notes.")
        self.assertEqual(self.client.post(f"/api/board/cards/{card['id']}/archive").status_code, 204)
        self.assertEqual(self.client.get("/api/board").json()["cards"], [])
        self.assertEqual(self.client.get(f"/api/board/cards/{card['id']}").status_code, 404)


class BoardToolTests(BoardFixture, unittest.TestCase):
    def test_operator_adds_cards_for_an_agent_or_teammate_and_comments(self):
        self.add_teammate()
        ticket = agents.issue_ticket(self.project["id"], "operator")
        reply = asyncio.run(tools.board_add_card(ticket, "Order packaging", "200 boxes", "forecasting"))
        self.assertIn("To do", reply)
        asyncio.run(tools.board_add_card(ticket, "Call the supplier", "", "Ana"))
        cards = {card["title"]: card for card in self.client.get("/api/board").json()["cards"]}
        self.assertEqual(cards["Order packaging"]["assignee"]["id"], "forecasting")
        self.assertEqual(cards["Call the supplier"]["assignee"]["name"], "ana")
        self.assertEqual(cards["Order packaging"]["created_by"], "Operator")
        listed = asyncio.run(tools.board_list(ticket))
        self.assertIn("[todo] Order packaging (for Forecasting)", listed)
        asyncio.run(tools.board_comment(ticket, cards["Order packaging"]["id"], "Supplier confirmed."))
        self.assertEqual(self.card(cards["Order packaging"]["id"])["comments"][-1]["author"], "Operator")

    def test_forecasting_may_read_and_comment_but_not_add(self):
        ticket = agents.issue_ticket(self.project["id"], "forecasting")
        self.assertEqual(asyncio.run(tools.board_list(ticket)), "The Board has no cards yet.")
        with self.assertRaises(tools.ToolError):
            asyncio.run(tools.board_add_card(ticket, "Sneaky card"))

    def test_tools_refuse_unknown_tickets_and_assignees(self):
        with self.assertRaises(tools.ToolError):
            asyncio.run(tools.board_list("not-a-ticket"))
        ticket = agents.issue_ticket(self.project["id"], "operator")
        for assignee in ("inventory", "nobody-here"):
            with self.subTest(assignee=assignee), self.assertRaises(tools.ToolError):
                asyncio.run(tools.board_add_card(ticket, "Card", "", assignee))
        self.assertEqual(self.client.get("/api/board").json()["cards"], [])


if __name__ == "__main__":
    unittest.main()
