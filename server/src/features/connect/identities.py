"""Which Claude and ChatGPT logins this computer is signed in to, for the Mula Connect helper.

The helper reports these to Mula (POST /api/connect/identities) so a person can link their own logins
to their Mula account (linking.py). Only a SHA-256 fingerprint and a masked label ever leave the
computer, never an email, a token or the files they come from:
- **Claude:** `claude auth status --json` (argv only, the runner's minimal environment), from its
  `orgId` and `email`. The label is the email masked ("ra…@gmail.com") and the plan name.
- **ChatGPT:** Codex's own login file (`$CODEX_HOME/auth.json`, default `~/.codex`). Only `auth_mode`
  and `tokens.account_id` are used; nothing else in the file is kept, logged or sent. A Codex signed in
  with an API key has no ChatGPT account, so it can't be linked.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal

from ..cli_adapters import registry
from ..cli_adapters.safety import build_environment

STATUS_TIMEOUT_SECONDS = 15
MAX_AUTH_FILE_BYTES = 1_000_000
CLAUDE_NOT_INSTALLED = "Claude Code isn't installed on your computer. Install it and run `claude auth login`, then press Add again."
CLAUDE_SIGNED_OUT = "Claude Code isn't signed in on your computer. Run `claude auth login`, then press Add again."
CLAUDE_UNREADABLE = "Mula Connect couldn't read Claude Code's login on your computer (`claude auth status`)."
CODEX_SIGNED_OUT = "Codex isn't signed in with ChatGPT on your computer. Run `codex login`, then press Add again."
CODEX_API_KEY = "Codex is signed in with an API key, not a ChatGPT account. Run `codex login` and choose ChatGPT, then press Add again."


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def mask_email(email: str) -> str:
    """"rafa@gmail.com" → "ra…@gmail.com": enough for the person to recognise, not to identify."""
    name, at, domain = email.partition("@")
    if not at:
        return "…"
    return f"{name[:2]}…@{domain}"


def claude_from_status(returncode: int, output: str) -> dict:
    """The report entry from `claude auth status --json`'s exit code and output."""
    try:
        status = json.loads(output)
    except json.JSONDecodeError:
        status = None
    if not isinstance(status, dict):
        if returncode != 0:
            return {"problem": CLAUDE_SIGNED_OUT}
        return {"problem": CLAUDE_UNREADABLE}
    email = status.get("email")
    if status.get("loggedIn") is not True or not isinstance(email, str) or "@" not in email:
        return {"problem": CLAUDE_SIGNED_OUT}
    org = status.get("orgId")
    if not isinstance(org, str):
        org = ""
    label = mask_email(email)
    plan = status.get("subscriptionType")
    if isinstance(plan, str) and plan.strip():
        label += f" (Claude {plan.strip().capitalize()})"
    return {"fingerprint": fingerprint(f"claude:{org}:{email.strip().lower()}"), "label": label}


async def claude_identity() -> dict:
    """Asks this computer's Claude Code which login it uses, as the runner would start it."""
    backend = registry.ADAPTERS["claude-session"].backend
    environment = build_environment(backend)
    binary = shutil.which(backend.binary, path=environment.get("PATH"))
    if binary is None:
        return {"problem": CLAUDE_NOT_INSTALLED}
    try:
        process = await asyncio.create_subprocess_exec(
            binary, "auth", "status", "--json", env=environment, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return {"problem": CLAUDE_UNREADABLE}
    try:
        output, _ = await asyncio.wait_for(process.communicate(), STATUS_TIMEOUT_SECONDS)
    except TimeoutError:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        await process.wait()
        return {"problem": CLAUDE_UNREADABLE}
    return claude_from_status(process.returncode, output.decode("utf-8", "replace"))


def codex_home(environment: dict[str, str]) -> Path:
    if environment.get("CODEX_HOME"):
        return Path(environment["CODEX_HOME"])
    return Path(environment.get("HOME") or Path.home()) / ".codex"


def codex_identity(home: Path) -> dict:
    """The report entry from Codex's login file in `home`. Only the login mode and the ChatGPT account
    id are looked at."""
    path = home / "auth.json"
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_AUTH_FILE_BYTES:
            return {"problem": CODEX_SIGNED_OUT}
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {"problem": CODEX_SIGNED_OUT}
    if not isinstance(saved, dict):
        return {"problem": CODEX_SIGNED_OUT}
    mode = saved.get("auth_mode")
    tokens = saved.get("tokens")
    account = None
    if isinstance(tokens, dict):
        account = tokens.get("account_id")
    if mode != "chatgpt" or not isinstance(account, str) or not account:
        if isinstance(mode, str) and mode != "chatgpt":
            return {"problem": CODEX_API_KEY}
        return {"problem": CODEX_SIGNED_OUT}
    digest = fingerprint(f"codex:{account}")
    return {"fingerprint": digest, "label": f"ChatGPT account ••••{digest[-4:]}"}
