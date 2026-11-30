"""Prints the Authorization header for one Mula project's MCP server, for Claude Code's headersHelper.

One-click Connect (connect/agent_setup.py) adds each project to Claude Code with
`"headersHelper": "<python> mula_mcp_header.py <project id> claude"`, so the key stays in an owner-only
file in this checkout and never sits in ~/.claude.json or on a command line. Standard library only:
Claude Code runs this every time it connects.
"""

import json
from pathlib import Path
import re
import stat
import sys

PROJECT_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
SECRET = re.compile(r"^mula_agent_[A-Za-z0-9_-]{20,80}$")
AGENTS = ("claude", "codex")
KEYS = Path(__file__).resolve().parents[2] / ".runtime" / "connect" / "agents"


def header(project_id: str, agent: str, folder: Path = KEYS) -> dict:
    if not PROJECT_ID.fullmatch(project_id) or agent not in AGENTS:
        raise ValueError("Usage: mula_mcp_header.py <project id> <claude|codex>")
    path = folder / f"{project_id}-{agent}.key"
    if path.is_symlink() or not path.is_file():
        raise ValueError("No Mula key for this project on this computer. Press Connect in Mula's Settings again.")
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ValueError(f"{path} can be read by other accounts on this computer; Mula won't use it. Press Connect again.")
    secret = path.read_text(encoding="utf-8").strip()
    if not SECRET.fullmatch(secret):
        raise ValueError("The saved Mula key is damaged. Press Connect in Mula's Settings again.")
    return {"Authorization": f"Bearer {secret}"}


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("Usage: mula_mcp_header.py <project id> <claude|codex>", file=sys.stderr)
        return 2
    try:
        print(json.dumps(header(argv[1], argv[2])))
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
