"""Acting as an account in a test that calls a service function directly, outside any request.

In the app, `database.act_as` runs once a request's account is known (src/common/database.py);
a direct call has no request, so without this its transactions carry nobody and the row-level
rules show it nothing.

    with acting_as(account_id):
        lease.acquire(...)
"""
from contextlib import contextmanager

from src.common import database


@contextmanager
def acting_as(account_id: str):
    token = database.ACTING_AS.set(account_id)
    try:
        yield
    finally:
        database.ACTING_AS.reset(token)
