import assert from "node:assert/strict";
import test from "node:test";
import { completion, MAX_MENU, matchCommands, moveActive, slashQuery } from "../services/slash.ts";

const command = (name, description = "", extra = {}) => ({ name, description, argument_hint: "", builtin: true, available: true, ...extra });
const COMMANDS = [
  command("compact", "Free up context by summarizing"), command("context", "Show current context usage"), command("clear", "Start a new session"),
  command("code-review", "Review the current diff"), command("model", "Set the AI model"), command("usage", "Show session cost"),
  command("docs", "Editable docs people share and comment on"),
];

test("the menu is open only while a command name is being typed at the start", () => {
  assert.equal(slashQuery("/"), "");
  assert.equal(slashQuery("/com"), "com");
  assert.equal(slashQuery("/compact "), null, "a space means the name is done and an argument follows");
  assert.equal(slashQuery("/compact keep this"), null);
  assert.equal(slashQuery("hello /com"), null);
  assert.equal(slashQuery(""), null);
  assert.equal(slashQuery("/a\nb"), null);
});

test("names that start with the query come first, then ones that contain it", () => {
  assert.deepEqual(matchCommands(COMMANDS, "co").map((entry) => entry.name), ["compact", "context", "code-review"]);
  assert.deepEqual(matchCommands(COMMANDS, "view").map((entry) => entry.name), ["code-review"]);
  assert.deepEqual(matchCommands(COMMANDS, "COMP").map((entry) => entry.name), ["compact"], "case does not matter");
});

test("a bare slash lists commands, capped", () => {
  const many = Array.from({ length: 30 }, (_, index) => command(`cmd${index}`));
  assert.equal(matchCommands(many, "").length, MAX_MENU);
});

test("descriptions match only for longer queries, so a short query isn't noisy", () => {
  assert.deepEqual(matchCommands(COMMANDS, "dif").map((entry) => entry.name), ["code-review"]);
  assert.deepEqual(matchCommands(COMMANDS, "di"), [], "two letters match names only");
});

test("nothing matches nonsense", () => {
  assert.deepEqual(matchCommands(COMMANDS, "zzzz"), []);
});

test("picking a command leaves the field ready for its argument", () => {
  assert.equal(completion(command("compact")), "/compact ");
  assert.equal(slashQuery(completion(command("compact"))), null, "the menu closes after picking");
});

test("arrow keys wrap around the list", () => {
  assert.equal(moveActive(0, 3, "ArrowDown"), 1);
  assert.equal(moveActive(2, 3, "ArrowDown"), 0);
  assert.equal(moveActive(0, 3, "ArrowUp"), 2);
  assert.equal(moveActive(1, 3, "ArrowUp"), 0);
  assert.equal(moveActive(0, 0, "ArrowDown"), 0);
});
