"""Writes that SQLite's database-wide lock used to serialise must stay exactly-once on PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
import unittest

from src.features.auth import accounts
from tests.support.account_fixture import AccountFixture


class ConcurrencyTests(AccountFixture, unittest.TestCase):
    def test_parallel_messages_get_distinct_increasing_ids(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            ids = list(pool.map(lambda index: accounts.add_message(self.project["id"], "user", f"m{index}"), range(12)))
        self.assertEqual(len(set(ids)), 12)
        self.assertEqual([message["id"] for message in accounts.history(self.project["id"])], sorted(ids))
