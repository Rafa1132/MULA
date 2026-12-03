"""Customer conversations reach the owner's inbox as tickets. No AI answers customers."""
import asyncio
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.main import app
from src.features.auth import accounts
from src.features.support import service as support
from tests.support.account_fixture import AccountFixture


class SupportFixture(AccountFixture):
    """An account with one project. Sending on WhatsApp is replaced by a list of what would have been
    sent, so nothing leaves the process."""

    def setUp(self):
        super().setUp()
        self.sent = []

        async def send_text(project_id, to, body):
            self.sent.append({"project": project_id, "to": to, "body": body})
            return f"wamid.out{len(self.sent)}"

        async def send_template(project_id, to):
            self.sent.append({"project": project_id, "to": to, "template": True})
            return f"wamid.tpl{len(self.sent)}"

        patcher = patch.dict(support.SENDERS, {"whatsapp": {"text": send_text, "template": send_template}})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.message_count = 0

    def inbound(self, text, contact="6281111111111", external_id=None, project_id=None, supported=True):
        """Record a customer message and process it, as the webhook's background task would."""
        self.message_count += 1
        if external_id is None:
            # Unique per call: the duplicate check would drop a repeated id, as it should.
            external_id = f"wamid.in{self.message_count}"
        stored = support.record_inbound(project_id or self.project["id"], "whatsapp", contact, "Budi", external_id, text, None, supported)
        if stored is not None:
            asyncio.run(support.process(*stored))
        return stored

    def conversation(self, contact="6281111111111"):
        with accounts.database() as db:
            return db.execute("SELECT * FROM support_conversations WHERE contact = %s", (contact,)).fetchone()

    def open_tickets(self):
        return self.client.get("/api/support/tickets").json()["tickets"]


class ConversationTests(SupportFixture, unittest.TestCase):
    def test_a_customer_message_opens_one_ticket_and_sends_nothing(self):
        self.inbound("How much is the nasi goreng?")
        self.inbound("And the mie goreng?")
        self.assertEqual(self.sent, [])
        tickets = self.open_tickets()
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0]["reason"], support.NEW_MESSAGE_REASON)
        self.assertIn("How much is the nasi goreng?", tickets[0]["summary"])
        self.assertEqual(self.conversation()["mode"], "human")
        # The follow-up is in the conversation, under the same ticket.
        bodies = [message["body"] for message in self.client.get(f"/api/support/conversations/{tickets[0]['conversation_id']}").json()["messages"]]
        self.assertEqual(bodies, ["How much is the nasi goreng?", "And the mie goreng?"])

    def test_a_retried_webhook_is_stored_once(self):
        self.assertIsNotNone(self.inbound("Hello", external_id="wamid.same"))
        self.assertIsNone(self.inbound("Hello", external_id="wamid.same"))
        self.assertEqual(len(self.open_tickets()), 1)

    def test_stop_is_honoured_until_start(self):
        self.inbound("STOP")
        self.inbound("How much is nasi goreng?")
        self.assertEqual(self.sent, [])
        self.assertEqual(self.open_tickets(), [])
        self.assertTrue(self.conversation()["opted_out"])
        # The owner can't message an opted-out customer either.
        conversation_id = self.conversation()["id"]
        self.assertEqual(self.client.post(f"/api/support/conversations/{conversation_id}/reply", json={"text": "Hi"}).status_code, 409)
        self.inbound("START")
        self.assertEqual(self.sent[-1]["body"], support.OPT_IN_REPLY)
        self.assertFalse(self.conversation()["opted_out"])

    def test_no_free_form_message_outside_the_24_hour_window(self):
        conversation_id, _ = support.record_inbound(self.project["id"], "whatsapp", "6283333333333", "", "wamid.old", "hello", None)
        with accounts.database() as db:
            db.execute("UPDATE support_conversations SET last_inbound_at = last_inbound_at - %s WHERE id = %s", (support.WINDOW_SECONDS + 60, conversation_id))
            row = support.conversation_row(db, conversation_id)
        with self.assertRaises(support.OutsideWindow):
            asyncio.run(support.deliver(row, "Hi again", "owner"))
        response = self.client.post(f"/api/support/conversations/{conversation_id}/reply", json={"text": "Hi again"})
        self.assertEqual(response.status_code, 409)
        self.assertIn("24 hours", response.json()["detail"])
        self.assertEqual(self.sent, [])
        # An approved template is the allowed way back, once one is configured.
        self.assertEqual(self.client.post(f"/api/support/conversations/{conversation_id}/template").status_code, 200)
        self.assertTrue(self.sent[-1]["template"])

    def test_owner_replies_and_resolves_from_the_inbox(self):
        self.inbound("Can I speak to a person?")
        ticket = self.open_tickets()[0]
        reply = self.client.post(f"/api/support/conversations/{ticket['conversation_id']}/reply", json={"text": "Hi Budi, this is Ani."})
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(self.sent[-1]["body"], "Hi Budi, this is Ani.")
        authors = [message["author"] for message in reply.json()["messages"]]
        self.assertEqual(authors, ["customer", "owner"])
        self.client.post(f"/api/support/tickets/{ticket['id']}/resolve")
        self.assertEqual(self.open_tickets(), [])
        # The customer's next message opens a new ticket.
        self.inbound("One more thing")
        self.assertEqual(len(self.open_tickets()), 1)

    def test_the_inbox_is_per_project(self):
        self.inbound("Help")
        ticket = self.open_tickets()[0]
        other = TestClient(app, cookies=self.client.cookies)
        self.open_new_project(other, "Second shop")
        self.assertEqual(other.get("/api/support/tickets").json()["tickets"], [])
        self.assertEqual(other.get(f"/api/support/conversations/{ticket['conversation_id']}").status_code, 404)
        self.assertEqual(other.post(f"/api/support/tickets/{ticket['id']}/resolve").status_code, 404)

    def test_media_is_noted_on_the_ticket(self):
        self.inbound("[image message]", supported=False)
        self.assertEqual(self.sent, [])
        self.assertIn(support.UNSUPPORTED_NOTE, self.open_tickets()[0]["summary"])


if __name__ == "__main__":
    unittest.main()
