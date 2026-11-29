import assert from "node:assert/strict";
import test from "node:test";
import { ROLE_HINTS, ROLE_LABELS, USERNAME, cleanUsername } from "../services/teammates.ts";

test("a typed username becomes the stored one, or nothing when it can't be one", () => {
  assert.equal(cleanUsername("  Sari "), "sari");
  assert.equal(cleanUsername("budi.s_2-x"), "budi.s_2-x");
  for (const bad of ["", "ab", "has space", "x".repeat(41), "sari!", "../x"]) assert.equal(cleanUsername(bad), "", bad);
  assert.ok(USERNAME.test("abc") && !USERNAME.test("ABC"), "stored names are lowercase");
});

test("every role has a label, and teammate roles explain themselves", () => {
  assert.deepEqual(Object.keys(ROLE_LABELS), ["owner", "editor", "member"]);
  assert.match(ROLE_HINTS.editor, /change/);
  assert.match(ROLE_HINTS.member, /Plan only/);
});
