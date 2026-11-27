"""Writes the browser tests' Claude Code fixtures from the real captures in
server/src/features/claude_code/tests/fixtures.

For each capture it saves the normalized events the server's parser produces and the blocks the
server's reducer builds from them, so the browser's reducer (src/features/claude/services/blocks.ts)
is tested against exactly what the server would save. Run from the server folder after the captures
or the parser change:

    .venv/bin/python scripts/export_claude_fixtures.py
"""
import json
from pathlib import Path
import sys

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))

from src.features.claude_code import protocol  # noqa: E402
from src.features.claude_code.blocks import Blocks  # noqa: E402

CAPTURES = SERVER / "src/features/claude_code/tests/fixtures"
TARGET = SERVER.parent / "src/features/claude/tests/fixtures"
# Captures worth testing in the browser. The permission prompt is answered (denied) as the owner would.
NAMES = ["read_only_bash", "permission_prompt", "slash_compact", "slash_clear", "slash_cost", "interrupt"]


def events_for(name: str) -> list[dict]:
    parser = protocol.Parser()
    events = []
    for line in (CAPTURES / f"{name}.jsonl").read_text(encoding="utf-8").splitlines():
        for event in parser.feed(line):
            # Raw tool input is held by the runner and never sent to the browser.
            event.pop("raw_input", None)
            events.append(event)
            if event["type"] == "permission_request":
                events.append({"type": "permission_answered", "request_id": event["request_id"], "allow": False, "expired": False})
    return events


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    for name in NAMES:
        events = events_for(name)
        blocks = Blocks()
        for event in events:
            blocks.apply(event)
        (TARGET / f"{name}.json").write_text(json.dumps({"events": events, "blocks": blocks.to_json()}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{name}: {len(events)} events -> {len(blocks.items)} blocks")


if __name__ == "__main__":
    main()
