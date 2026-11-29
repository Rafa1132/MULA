"""Project teammates: adding by username, roles, removing and leaving."""
import unittest

from fastapi.testclient import TestClient

from src.main import app
from tests.support.account_fixture import AccountFixture


class MemberTests(AccountFixture, unittest.TestCase):
    def teammate(self, username):
        """Another account with its own project, not yet on ours."""
        client = TestClient(app)
        account, _ = self.switch_to_new_account(username, client)
        return client, account

    def open_ours(self, client):
        client.headers["X-Mula-Project"] = self.project["id"]
        return client

    def add(self, username, role="member"):
        return self.client.post("/api/project/members", json={"username": username, "role": role})

    def test_the_owner_adds_a_teammate_by_username_who_can_then_open_the_project(self):
        client, account = self.teammate("sari")
        self.assertEqual(self.open_ours(client).get("/api/project").status_code, 404, "not on the project yet")
        added = self.add("  SARI ", "editor")
        self.assertEqual(added.status_code, 201, added.text)
        self.assertEqual(added.json(), {"account_id": account["id"], "username": "sari", "role": "editor", "you": False,
                                         "openrouter_allowed": False})
        self.assertEqual(client.get("/api/project").json()["role"], "editor")
        listing = self.client.get("/api/project/members").json()
        self.assertEqual([(member["username"], member["role"], member["you"]) for member in listing["members"]],
                         [("owner", "owner", True), ("sari", "editor", False)])
        # The shared project shows in the teammate's own project list too.
        self.assertIn(self.project["id"], [project["id"] for project in client.get("/api/projects").json()])

    def test_adding_refuses_unknown_names_duplicates_and_bad_roles(self):
        self.teammate("sari")
        self.assertEqual(self.add("nobody").status_code, 404)
        self.assertEqual(self.add("sari", "owner").status_code, 422)
        self.assertEqual(self.add("sari", "admin").status_code, 422)
        self.assertEqual(self.add("sari").status_code, 201)
        self.assertEqual(self.add("sari", "editor").status_code, 409)
        self.assertEqual(self.add("owner").status_code, 409, "the owner is already on it")
        roles = [member["role"] for member in self.client.get("/api/project/members").json()["members"]]
        self.assertEqual(roles, ["owner", "member"], "a refused add changes nothing")

    def test_only_the_owner_manages_teammates(self):
        client, sari = self.teammate("sari")
        _, budi = self.teammate("budi")
        self.add("sari", "editor")
        self.add("budi")
        self.open_ours(client)
        self.assertEqual(client.get("/api/project/members").status_code, 200, "teammates can see who is on it")
        self.assertEqual(client.post("/api/project/members", json={"username": "budi", "role": "editor"}).status_code, 403)
        self.assertEqual(client.patch(f"/api/project/members/{budi['id']}", json={"role": "editor"}).status_code, 403)
        self.assertEqual(client.delete(f"/api/project/members/{budi['id']}").status_code, 403)

    def test_roles_change_but_the_owner_stays_the_owner(self):
        _, sari = self.teammate("sari")
        self.add("sari")
        changed = self.client.patch(f"/api/project/members/{sari['id']}", json={"role": "editor"})
        self.assertEqual(changed.json()["role"], "editor")
        owner_id = self.client.get("/api/project/members").json()["members"][0]["account_id"]
        self.assertEqual(self.client.patch(f"/api/project/members/{owner_id}", json={"role": "member"}).status_code, 409)
        self.assertEqual(self.client.delete(f"/api/project/members/{owner_id}").status_code, 409)
        self.assertEqual(self.client.patch("/api/project/members/not-an-id", json={"role": "member"}).status_code, 422)

    def test_removing_or_leaving_ends_access_at_once(self):
        client, sari = self.teammate("sari")
        _, budi = self.teammate("budi")
        self.add("sari")
        self.add("budi")
        self.open_ours(client)
        self.assertEqual(self.client.delete(f"/api/project/members/{budi['id']}").status_code, 204)
        self.assertEqual(client.delete(f"/api/project/members/{sari['id']}").status_code, 204, "a teammate can leave")
        self.assertEqual(client.get("/api/project").status_code, 404)
        self.assertEqual(client.get("/api/chats").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/project/members/{sari['id']}").status_code, 404, "already gone")
