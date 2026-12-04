"""One-time setup codes: how the hosted web app connects a computer it can't reach.

Settings on the hosted site gives a one-line command with a short code in it (`connect.sh <code>
claude`). The script on the person's computer trades the code for a computer key once, then sets
everything up there (computer_setup.py). The code is the only thing in the pasted line, so it is
short-lived (10 minutes), works once, and only its HMAC is kept, in memory. That is enough because
the API runs as one process, as Mula Connect's helper records already require (jobs.HELPERS).
"""

import hashlib
import hmac
import re
import secrets
import time

from fastapi import HTTPException

from ...common import config
from ...common.database import act_as, database
from . import keys, linking

CODE_SECONDS = 10 * 60
# No 0/O or 1/l/I, so a code read aloud or retyped still works.
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
HALF = 4
CODE = re.compile(rf"^[{ALPHABET}]{{{HALF}}}-[{ALPHABET}]{{{HALF}}}$")
AGENTS = ("claude", "codex")
EXPIRED = "This code has expired or was already used. Make a new one in Settings → Coding agents."
# Redeem tries per address per window: a code can't be guessed in its 10 minutes.
REDEEM_TRIES = 10
REDEEM_WINDOW = 60
MAX_CODES = 5000

# hmac(code) -> (account_id, expires at). Nothing else is kept.
CODES: dict[str, tuple[str, float]] = {}
TRIES: dict[str, list[float]] = {}


def digest(code: str) -> str:
    return hmac.new(linking.secret_key(), code.encode("utf-8"), hashlib.sha256).hexdigest()


def forget_expired(now: float) -> None:
    for key in [key for key, (_, expires) in CODES.items() if expires <= now]:
        del CODES[key]


def new_code(account_id: str, now: float | None = None) -> str:
    """A fresh code for this account; it works once in the next CODE_SECONDS."""
    if now is None:
        now = time.time()
    forget_expired(now)
    if len(CODES) >= MAX_CODES:
        raise HTTPException(503, "Too many people are connecting right now. Try again in a few minutes.")
    halves = ["".join(secrets.choice(ALPHABET) for _ in range(HALF)) for _ in range(2)]
    code = "-".join(halves)
    CODES[digest(code)] = (account_id, now + CODE_SECONDS)
    return code


def command(code: str, agent: str) -> str:
    """The line to paste in Terminal. The server's address comes from config, the code from new_code."""
    if agent not in AGENTS or not CODE.fullmatch(code):
        raise HTTPException(422, "That isn't a coding agent Mula can connect.")
    return f"curl -fsSL {config.server_url()}/api/connect/connect.sh | bash -s -- {code} {agent}"


def allowed(address: str, now: float) -> bool:
    recent = [moment for moment in TRIES.get(address, []) if moment > now - REDEEM_WINDOW]
    if len(recent) >= REDEEM_TRIES:
        TRIES[address] = recent
        return False
    recent.append(now)
    TRIES[address] = recent
    return True


def redeem(code: str, label: str, address: str, now: float | None = None) -> dict:
    """Trades a code for a new computer key (shown this once). Every refusal looks the same."""
    if now is None:
        now = time.time()
    if not allowed(address, now):
        raise HTTPException(429, "Too many tries. Wait a minute, then paste the command again.")
    forget_expired(now)
    entry = None
    if CODE.fullmatch(code):
        entry = CODES.pop(digest(code), None)
    if entry is None:
        raise HTTPException(404, EXPIRED)
    account_id, _ = entry
    # The code was made by this account, so the rest of the request acts as it.
    act_as(account_id)
    label = keys.clean_label(label)
    # Running the command again on the same computer replaces its key instead of adding one.
    with database() as db:
        db.execute("""UPDATE connect_keys SET revoked_at = now() WHERE account_id = %s AND purpose = %s
                      AND label = %s AND revoked_at IS NULL""", (account_id, keys.COMPUTER, label))
    key, secret = keys.create_key(account_id, label)
    username = keys.resolve_key(f"Bearer {secret}")["username"]
    return {"key": key, "secret": secret, "username": username}
