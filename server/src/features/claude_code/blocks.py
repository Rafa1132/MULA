"""Builds the saved shape of a Claude Code reply from its events.

A reply is an ordered list of blocks, so a reloaded chat shows the same text, tool activity,
permission decisions and notices as the live one:

    {"type": "text", "text": "..."}
    {"type": "tool", "id", "name", "summary", "input", "result": {"content", "is_error"} | None,
     "permission": None | "pending" | "allowed" | "denied" | "expired"}
    {"type": "compact", "trigger", "before", "after"}      /compact ran
    {"type": "reset"}                                      /clear started a new conversation
    {"type": "result", "turns", "tokens": {"input", "output"}, "denied_tools"}    how the turn ended

The same reducer exists in the browser (src/features/project/services/blocks.ts) for live
rendering; both are tested against the same event sequences."""

from copy import deepcopy

MAX_BLOCKS = 400


class Blocks:
    def __init__(self):
        self.items: list[dict] = []

    def tool(self, tool_use_id: str) -> dict | None:
        for block in reversed(self.items):
            if block["type"] == "tool" and block["id"] == tool_use_id:
                return block
        return None

    def add(self, block: dict) -> None:
        if len(self.items) < MAX_BLOCKS:
            self.items.append(block)

    def apply(self, event: dict) -> None:
        kind = event["type"]
        if kind == "token":
            if self.items and self.items[-1]["type"] == "text":
                self.items[-1]["text"] += event["content"]
            else:
                self.add({"type": "text", "text": event["content"]})
        elif kind == "tool_use":
            self.add({"type": "tool", "id": event["id"], "name": event["name"], "summary": event["summary"],
                      "input": event["input"], "result": None, "permission": None})
        elif kind == "tool_result":
            block = self.tool(event["tool_use_id"])
            if block is not None:
                block["result"] = {"content": event["content"], "is_error": event["is_error"]}
        elif kind == "permission_request":
            block = self.tool(event["tool_use_id"])
            if block is None:
                # The prompt arrived before its tool_use (or without one): show it as its own row.
                block = {"type": "tool", "id": event["tool_use_id"], "name": event["tool"], "summary": event["summary"],
                         "input": event["input"], "result": None, "permission": None}
                self.add(block)
            block["permission"] = "pending"
            block["request_id"] = event["request_id"]
        elif kind == "permission_answered":
            for block in self.items:
                if block["type"] == "tool" and block.get("request_id") == event["request_id"]:
                    if event.get("expired"):
                        block["permission"] = "expired"
                    elif event["allow"]:
                        block["permission"] = "allowed"
                    else:
                        block["permission"] = "denied"
        elif kind == "compact":
            self.add({"type": "compact", "trigger": event["trigger"], "before": event["before"], "after": event["after"]})
        elif kind == "reset":
            self.add({"type": "reset"})
        elif kind == "result":
            self.add({"type": "result", "turns": event["turns"], "tokens": event["tokens"], "denied_tools": event["denied_tools"]})

    def text(self) -> str:
        return "".join(block["text"] for block in self.items if block["type"] == "text")

    def to_json(self) -> list[dict]:
        """What is saved. A prompt still pending when the turn ended can never be answered, so it is
        stored as expired; the request id is internal and is not kept."""
        saved = deepcopy(self.items)
        for block in saved:
            if block["type"] == "tool":
                if block["permission"] == "pending":
                    block["permission"] = "expired"
                block.pop("request_id", None)
        return saved
