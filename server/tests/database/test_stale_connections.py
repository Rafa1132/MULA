"""A pooled connection the server has closed is replaced, not handed to a request.

Neon closes connections that sit idle, so after a quiet spell the pool held dead connections and the
first requests failed with "SSL connection has been closed unexpectedly". Terminating the backend
here stands in for Neon closing it.
"""
import unittest

from src.common import database
from tests.support.database_fixture import DatabaseFixture, admin_connection


class StaleConnectionTests(DatabaseFixture, unittest.TestCase):
    def test_a_connection_the_server_closed_is_replaced(self):
        with database.database() as connection:
            closed_pid = connection.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
        # The connection is back in the pool, idle. The server now closes it.
        admin = admin_connection()
        self.addCleanup(admin.close)
        admin.execute("SELECT pg_terminate_backend(%s)", (closed_pid,))

        with database.database() as connection:
            pid = connection.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
        self.assertNotEqual(pid, closed_pid)


if __name__ == "__main__":
    unittest.main()
