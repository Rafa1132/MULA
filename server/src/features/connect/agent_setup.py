"""One-click Connect on the person's computer (scripts/mula_connect.py --setup): add each project's Mula
MCP server to Claude Code and Codex, with the keys the server handed out (computer_setup.py).

- Claude Code gets `claude mcp add-json --scope user` with a headersHelper: Claude Code runs
  scripts/mula_mcp_header.py when it connects, which reads the key from an owner-only file. The key is
  never in a command line or in ~/.claude.json.
- Codex has no such helper, so its key goes in its own `[mcp_servers.<name>]` block in config.toml,
  which is what the manual setup has people paste today. Everything else in the file stays as it was.

Only Mula's own entries are added or replaced: a server of the same name that isn't a Mula address is
left alone and reported. One that is another Mula project's (two accounts, or two projects, with the same
name on one computer) is kept too, and this project gets `<name>-<first 4 id characters>` instead.
"""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

PROJECT_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SECRET = re.compile(r"^mula_agent_[A-Za-z0-9_-]{20,80}$")
URL = re.compile(r"^https?://[A-Za-z0-9.:\[\]-]+/workspace-mcp/[0-9a-f-]{36}/[a-z0-9-]{1,60}$")
MULA_ADDRESS = "/workspace-mcp/"
AGENTS = ("claude", "codex")
COMMAND_SECONDS = 30
TABLE = re.compile(r"^\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*(#.*)?$")


class SetupError(Exception):
    """Something the person can fix; the message says what."""


def checked_server(server: dict) -> dict:
    """A server entry from Mula, checked before any of it reaches a command or a config file."""
    fields = {"project_id": PROJECT_ID, "name": NAME, "secret": SECRET, "url": URL}
    for field, pattern in fields.items():
        value = server.get(field)
        if not isinstance(value, str) or not pattern.fullmatch(value):
            raise SetupError("Mula sent a server this computer can't use. Update Mula (git pull) and try again.")
    if server.get("agent") not in AGENTS:
        raise SetupError("Mula sent a server for an agent this computer doesn't know.")
    return server


def key_folder(root: Path) -> Path:
    return root / ".runtime" / "connect" / "agents"


def key_path(root: Path, project_id: str, agent: str) -> Path:
    if not PROJECT_ID.fullmatch(project_id) or agent not in AGENTS:
        raise SetupError("That isn't a project or agent Mula knows.")
    return key_folder(root) / f"{project_id}-{agent}.key"


def write_private(path: Path, text: str, mode: int = 0o600) -> None:
    """Writes `text` atomically, readable by this account only (or with `mode`)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=".mula-", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def save_key(root: Path, server: dict) -> Path:
    folder = key_folder(root)
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    path = key_path(root, server["project_id"], server["agent"])
    write_private(path, server["secret"] + "\n")
    return path


def header_command(python: Path, script: Path, project_id: str, agent: str) -> str:
    """What Claude Code runs to get the Authorization header. Paths are quoted for its shell."""
    if not PROJECT_ID.fullmatch(project_id) or agent not in AGENTS:
        raise SetupError("That isn't a project or agent Mula knows.")
    return f"{json.dumps(str(python))} {json.dumps(str(script))} {project_id} {agent}"


def run(argv: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=COMMAND_SECONDS, check=False)


def own_name(server: dict) -> str:
    """The name for this project when its usual name is taken by another Mula project."""
    return f"{server['name']}-{server['project_id'][:4]}"


def add_to_claude(binary: str, server: dict, helper: str, env: dict[str, str], runner=run) -> str | None:
    """Adds the server to Claude Code (user scope). Returns None when added, else why it was skipped."""
    name = server["name"]
    this_project = f"{MULA_ADDRESS}{server['project_id']}"
    found = runner([binary, "mcp", "get", name], env)
    if found.returncode == 0 and this_project not in found.stdout:
        if MULA_ADDRESS not in found.stdout:
            return f"Claude Code already has a server named {name} that isn't this Mula project; it was left alone."
        # Another Mula project has this name: keep it, and use this project's own name.
        name = own_name(server)
        found = runner([binary, "mcp", "get", name], env)
        if found.returncode == 0 and this_project not in found.stdout:
            return f"Claude Code already has servers named {server['name']} and {name} for other projects; both were left alone."
    if found.returncode == 0:
        runner([binary, "mcp", "remove", "--scope", "user", name], env)
    entry = json.dumps({"type": "http", "url": server["url"], "headersHelper": helper})
    added = runner([binary, "mcp", "add-json", "--scope", "user", name, entry], env)
    if added.returncode != 0:
        detail = (added.stderr or added.stdout).strip().splitlines()
        reason = "Claude Code refused it."
        if detail:
            reason = detail[-1][:200]
        return f"Couldn't add {name} to Claude Code: {reason}"
    return None


def codex_block(server: dict, name: str) -> str:
    """The lines Codex reads for one server. Every value was checked by checked_server, so none holds
    a quote or a newline."""
    return (f"[mcp_servers.{name}]\n"
            f"url = \"{server['url']}\"\n"
            f"http_headers = {{ \"Authorization\" = \"Bearer {server['secret']}\" }}\n")


def block_bounds(lines: list[str], name: str) -> tuple[int, int] | None:
    """Where `[mcp_servers.<name>]` and its own sub-tables start and end in config.toml, if present."""
    own = f"mcp_servers.{name}"
    start = None
    for index, line in enumerate(lines):
        match = TABLE.match(line)
        if match is None:
            continue
        table = match.group(1)
        if start is None:
            if table == own:
                start = index
        elif table != own and not table.startswith(own + "."):
            return start, index
    if start is None:
        return None
    return start, len(lines)


def block_urls(lines: list[str], bounds: tuple[int, int]) -> list[str]:
    start, end = bounds
    return [line for line in lines[start:end] if line.lstrip().startswith("url")]


def with_codex_server(text: str, server: dict) -> str | None:
    """config.toml with this server's block added or replaced; None if the name belongs to a server
    that isn't Mula's (or to other Mula projects under both names). Lines outside the block are kept
    exactly."""
    lines = text.splitlines(keepends=True)
    this_project = f"{MULA_ADDRESS}{server['project_id']}"
    name = server["name"]
    bounds = block_bounds(lines, name)
    if bounds is not None and not any(this_project in url for url in block_urls(lines, bounds)):
        if not any(MULA_ADDRESS in url for url in block_urls(lines, bounds)):
            return None
        # Another Mula project has this name: keep it, and use this project's own name.
        name = own_name(server)
        bounds = block_bounds(lines, name)
        if bounds is not None and not any(this_project in url for url in block_urls(lines, bounds)):
            return None
    block = codex_block(server, name)
    if bounds is None:
        prefix = text
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        if prefix:
            prefix += "\n"
        return prefix + block
    start, end = bounds
    tail = lines[end:]
    if tail:
        block += "\n"
    return "".join(lines[:start]) + block + "".join(tail)


def add_to_codex(config_path: Path, server: dict) -> str | None:
    """Adds the server to Codex's config.toml. Returns None when added, else why it was skipped."""
    if config_path.is_symlink():
        return f"{config_path} is a link; Mula doesn't write through links."
    text = ""
    mode = 0o600
    if config_path.exists():
        text = config_path.read_text(encoding="utf-8")
        mode = config_path.stat().st_mode & 0o777
        backup = config_path.with_name(config_path.name + ".before-mula")
        if not backup.exists():
            write_private(backup, text, mode)
    updated = with_codex_server(text, server)
    if updated is None:
        return f"Codex already has a server named {server['name']} that isn't this Mula project; it was left alone."
    write_private(config_path, updated, mode)
    return None
