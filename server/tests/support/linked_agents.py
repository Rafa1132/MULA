"""Linking a test account's Claude or ChatGPT (connect/linking.py) without a real login.

Nothing is linked by default, so tests about something else link what they use here. The fingerprint
stands for "the login on this computer"; the helper record gets the same one, as if the account's
Mula Connect helper had reported it."""
from src.common.database import system_database
from src.features.connect import jobs, linking

FINGERPRINTS = {"claude": "c" * 64, "codex": "d" * 64}
LABELS = {"claude": "te…@example.com (Claude Pro)", "codex": "ChatGPT account ••••dddd"}


def link_agent(account_id: str, agent: str = "claude", fingerprint: str | None = None) -> None:
    if fingerprint is None:
        fingerprint = FINGERPRINTS[agent]
    # Set-up outside any request: written on the system login, as row-level rules expect.
    with system_database() as db:
        db.execute("""INSERT INTO linked_agents (account_id, agent, identity_hash, label) VALUES (%s, %s, %s, %s)
                      ON CONFLICT (account_id, agent) DO NOTHING""",
                   (account_id, agent, linking.identity_hash(fingerprint), LABELS[agent]))
    report_login(account_id, agent, fingerprint)


def report_login(account_id: str, agent: str, fingerprint: str | None = None) -> None:
    """As if the account's helper said its computer is signed in to this login."""
    if fingerprint is None:
        fingerprint = FINGERPRINTS[agent]
    jobs.helper_for(account_id).identities[agent] = {"fingerprint": fingerprint, "label": LABELS[agent]}
