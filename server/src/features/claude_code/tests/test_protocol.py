"""protocol.py and blocks.py against lines captured from the real `claude` 2.1.311
(tests/fixtures), plus the lines Mula sends."""

import json
from pathlib import Path
import unittest

from src.features.claude_code import protocol
from src.features.claude_code.blocks import Blocks

FIXTURES = Path(__file__).parent / "fixtures"


def events_of(name: str) -> list[dict]:
    parser = protocol.Parser()
    found = []
    for line in (FIXTURES / f"{name}.jsonl").read_text().splitlines():
        found += parser.feed(line)
    return found


def kinds(events):
    return [event["type"] for event in events]


class SendingTests(unittest.TestCase):
    def test_user_lines_carry_the_text_as_is(self):
        line = protocol.user_line("/compact keep the decisions")
        self.assertTrue(line.endswith("\n"))
        message = json.loads(line)
        self.assertEqual(message["type"], "user")
        self.assertEqual(message["message"], {"role": "user", "content": "/compact keep the decisions"})

    def test_allow_repeats_the_original_input_and_deny_says_why(self):
        allow = json.loads(protocol.permission_response_line("r1", True, {"file_path": "/x", "content": "hi"}))["response"]
        self.assertEqual((allow["subtype"], allow["request_id"]), ("success", "r1"))
        self.assertEqual(allow["response"], {"behavior": "allow", "updatedInput": {"file_path": "/x", "content": "hi"}})
        deny = json.loads(protocol.permission_response_line("r2", False, {"a": 1}, "No."))["response"]["response"]
        self.assertEqual(deny, {"behavior": "deny", "message": "No.", "interrupt": False})
        self.assertNotIn("updatedInput", deny)

    def test_control_lines(self):
        self.assertEqual(json.loads(protocol.interrupt_line("i1"))["request"], {"subtype": "interrupt"})
        self.assertEqual(json.loads(protocol.initialize_line("n1"))["request"]["subtype"], "initialize")
        self.assertEqual(json.loads(protocol.unsupported_request_line("u1"))["response"]["subtype"], "error")


class RealCaptureTests(unittest.TestCase):
    def test_initialize_gives_commands_and_models_but_not_the_account(self):
        (event,) = events_of("initialize")
        self.assertEqual((event["type"], event["ok"]), ("control_response", True))
        info = protocol.initialize_info(event["payload"])
        names = [command["name"] for command in info["commands"]]
        self.assertGreater(len(names), 20)
        self.assertIn("compact", names)
        # /cost works but is an alias of /usage, so only /usage is listed.
        self.assertIn("usage", names)
        self.assertNotIn("cost", names)
        self.assertEqual(info["permission_mode"], "default")
        self.assertTrue(info["models"])
        self.assertTrue(all(set(command) == {"name", "description", "argument_hint", "builtin"} for command in info["commands"]))
        # Only these keys are copied; the answer's account (email, organization), pid and paths are not.
        self.assertEqual(set(info), {"commands", "models", "permission_mode"})
        self.assertNotIn("user@example.com", json.dumps(info))
        self.assertTrue(all(set(model) == {"value", "name", "description", "resolved"} for model in info["models"]))

    def test_a_read_only_tool_turn_shows_the_tool_its_result_and_the_text(self):
        events = events_of("read_only_bash")
        tool = next(event for event in events if event["type"] == "tool_use")
        self.assertEqual((tool["name"], tool["summary"]), ("Bash", "ls"))
        result = next(event for event in events if event["type"] == "tool_result")
        self.assertEqual((result["tool_use_id"], result["content"], result["is_error"]), (tool["id"], "hello.txt", False))
        self.assertIn("hello.txt", "".join(event["content"] for event in events if event["type"] == "token"))
        self.assertEqual(events[-1]["type"], "result")
        self.assertEqual(events[-1]["denied_tools"], [])

    def test_a_turns_tokens_come_from_its_own_usage_not_the_running_total(self):
        # slash_unknown is the third turn of its session: the session's running total is far larger.
        result = events_of("slash_unknown")[-1]
        self.assertEqual(result["tokens"], {"input": 2 + 10245 + 10892, "output": 83})
        self.assertNotIn("cost", result)
        # A command that never reached the model used no tokens.
        self.assertEqual(events_of("slash_cost")[-1]["tokens"], {"input": 0, "output": 0})

    def test_unreadable_usage_counts_as_nothing(self):
        for usage in (None, "x", [], {"input_tokens": "9", "output_tokens": True}, {"input_tokens": -5}):
            self.assertEqual(protocol.turn_tokens(usage), {"input": 0, "output": 0}, usage)

    def test_model_choices_keep_the_real_model_id(self):
        (event,) = events_of("initialize")
        models = {model["value"]: model["resolved"] for model in protocol.initialize_info(event["payload"])["models"]}
        self.assertEqual(models["opus"], "claude-opus-5-5")
        self.assertEqual(models["sonnet"], "claude-sonnet-5-5")

    def test_a_streamed_message_is_not_shown_twice(self):
        # Each reply arrives as deltas and again as a complete `assistant` message.
        events = events_of("read_only_bash")
        text = "".join(event["content"] for event in events if event["type"] == "token")
        self.assertEqual(text.count("hello.txt"), 1)

    def test_a_permission_prompt_becomes_one_clean_event(self):
        request = next(event for event in events_of("permission_prompt") if event["type"] == "permission_request")
        self.assertEqual(request["tool"], "Write")
        self.assertEqual(request["summary"], request["raw_input"]["file_path"])
        self.assertIn('"content": "hi"', request["input"])
        self.assertTrue(request["suggests_accept_edits"])
        self.assertTrue(request["request_id"] and request["tool_use_id"].startswith("toolu_"))

    def test_the_denial_reaches_claude_as_an_error_result_and_is_reported(self):
        events = events_of("permission_prompt")
        result = next(event for event in events if event["type"] == "tool_result")
        self.assertTrue(result["is_error"])
        self.assertEqual(events[-1]["denied_tools"], ["Write"])

    def test_command_outputs_arrive_as_text_with_the_command_named_in_the_result(self):
        for name, command, needle in (("slash_cost", "cost", "subscription"), ("slash_context", "context", "Context Usage"), ("slash_help", None, "isn't available")):
            with self.subTest(command=name):
                events = events_of(name)
                self.assertIn(needle, "".join(event["content"] for event in events if event["type"] == "token"))
                # A command that works is named in the result; one that isn't available is not.
                self.assertEqual(events[-1]["local_command"], command)

    def test_compact_shows_one_notice_and_hides_the_replayed_outputs(self):
        events = events_of("slash_compact")
        self.assertEqual([event["type"] for event in events if event["type"] in ("compact", "token", "result")], ["compact", "result"])
        compact = next(event for event in events if event["type"] == "compact")
        self.assertEqual(compact["trigger"], "manual")
        self.assertGreater(compact["before"], compact["after"])

    def test_clear_reports_the_new_conversation(self):
        reset = next(event for event in events_of("slash_clear") if event["type"] == "reset")
        self.assertRegex(reset["conversation_id"], r"^[0-9a-f-]{36}$")

    def test_an_interrupt_ends_in_an_error_result_with_the_answer_to_the_request(self):
        events = events_of("interrupt")
        self.assertIn("control_response", kinds(events))
        self.assertEqual(events[-1]["subtype"], "error_during_execution")
        self.assertTrue(events[-1]["is_error"])

    def test_an_unknown_command_is_just_text_from_claude(self):
        events = events_of("slash_unknown")
        self.assertIn("isn't a command", "".join(event["content"] for event in events if event["type"] == "token"))
        self.assertIsNone(events[-1]["local_command"])


class RobustnessTests(unittest.TestCase):
    def test_garbage_and_unknown_lines_are_ignored(self):
        parser = protocol.Parser()
        for line in ("", "not json", "[]", "42", '{"type": "something_new"}', '{"type": "system", "subtype": "never_seen"}',
                     '{"type": "stream_event"}', '{"type": "assistant", "message": 5}', '{"type": "user", "message": {"content": 3}}',
                     '{"type": "control_request", "request": {}}'):
            self.assertEqual(parser.feed(line), [], line)

    def test_other_control_requests_are_reported_so_they_can_be_refused(self):
        events = protocol.Parser().feed(json.dumps({"type": "control_request", "request_id": "h1", "request": {"subtype": "hook_callback"}}))
        self.assertEqual(events, [{"type": "unsupported_request", "request_id": "h1", "subtype": "hook_callback"}])

    def test_secrets_in_text_and_tool_output_are_scrubbed(self):
        parser = protocol.Parser()
        token = "sk-abcdefghijklmnopqrstuvwxyz0123"
        delta = {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": f"key {token}"}}}
        self.assertNotIn(token, json.dumps(parser.feed(json.dumps(delta))))
        output = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": f"API_KEY={token}", "is_error": False}]}}
        self.assertNotIn(token, json.dumps(parser.feed(json.dumps(output))))
        use = {"type": "assistant", "message": {"id": "m", "content": [{"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": f"curl -H 'Bearer {token}'"}}]}}
        self.assertNotIn(token, json.dumps(parser.feed(json.dumps(use))))

    def test_long_tool_output_and_inputs_are_cut(self):
        parser = protocol.Parser()
        big = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": "x" * 100_000, "is_error": False}]}}
        (event,) = parser.feed(json.dumps(big))
        self.assertLess(len(event["content"]), protocol.TOOL_RESULT_LIMIT + 20)
        self.assertLess(len(protocol.input_preview({"content": "y" * 50_000})), protocol.INPUT_LIMIT + 20)
        self.assertLessEqual(len(protocol.describe_tool("Bash", {"command": "z" * 5000})), protocol.SUMMARY_LIMIT + 6)

    def test_command_descriptions_are_one_short_line(self):
        entry = protocol.command_entry({"name": "x", "description": "word\n  " * 300, "argumentHint": "[a]", "builtin": True})
        self.assertLessEqual(len(entry["description"]), protocol.DESCRIPTION_LIMIT + 6)
        self.assertNotIn("\n", entry["description"])
        self.assertIsNone(protocol.command_entry({"description": "no name"}))
        self.assertIsNone(protocol.command_entry("nope"))

    def test_a_new_turn_after_compact_is_shown_again(self):
        parser = protocol.Parser()
        parser.feed(json.dumps({"type": "system", "subtype": "compact_boundary", "compact_metadata": {}}))
        message = {"type": "assistant", "message": {"id": "a", "content": [{"type": "text", "text": "replayed"}]}}
        self.assertEqual(parser.feed(json.dumps(message)), [])
        parser.feed(json.dumps({"type": "result", "subtype": "success"}))
        self.assertEqual([event["content"] for event in parser.feed(json.dumps(message))], ["replayed"])


class BlocksTests(unittest.TestCase):
    def build(self, name):
        blocks = Blocks()
        for event in events_of(name):
            blocks.apply(event)
        return blocks

    def test_a_tool_turn_becomes_ordered_blocks(self):
        blocks = self.build("read_only_bash")
        self.assertEqual([block["type"] for block in blocks.items][:2], ["tool", "text"])
        tool = blocks.items[0]
        self.assertEqual((tool["name"], tool["result"]["content"], tool["permission"]), ("Bash", "hello.txt", None))
        self.assertEqual(blocks.items[-1]["type"], "result")
        self.assertIn("hello.txt", blocks.text())

    def test_a_denied_prompt_is_recorded_on_its_tool(self):
        blocks = Blocks()
        for event in events_of("permission_prompt"):
            blocks.apply(event)
            if event["type"] == "permission_request":
                blocks.apply({"type": "permission_answered", "request_id": event["request_id"], "allow": False, "expired": False})
        tool = next(block for block in blocks.items if block["type"] == "tool")
        self.assertEqual(tool["permission"], "denied")
        self.assertTrue(tool["result"]["is_error"])

    def test_saving_never_keeps_a_pending_prompt_or_the_request_id(self):
        blocks = Blocks()
        for event in events_of("permission_prompt"):
            if event["type"] == "permission_request":
                blocks.apply(event)
        self.assertEqual(blocks.items[0]["permission"], "pending")
        saved = blocks.to_json()
        self.assertEqual(saved[0]["permission"], "expired")
        self.assertNotIn("request_id", saved[0])
        self.assertEqual(blocks.items[0]["permission"], "pending", "saving does not change the live blocks")

    def test_compact_and_reset_are_blocks(self):
        self.assertEqual([block["type"] for block in self.build("slash_compact").items], ["compact", "result"])
        self.assertEqual([block["type"] for block in self.build("slash_clear").items], ["reset", "result"])

    def test_the_block_list_is_bounded(self):
        blocks = Blocks()
        for index in range(1000):
            blocks.apply({"type": "tool_use", "id": str(index), "name": "Read", "summary": "", "input": ""})
        self.assertLessEqual(len(blocks.items), 400)


if __name__ == "__main__":
    unittest.main()
