import assert from "node:assert/strict";
import test from "node:test";
import { accountHref, returnPathFrom, safeReturnPath } from "../services/return-path.ts";

test("a path on this site is kept, with its query and hash", () => {
  assert.equal(safeReturnPath("/mula-catalogue/sales"), "/mula-catalogue/sales");
  assert.equal(safeReturnPath("/workspace?added=sales#agents"), "/workspace?added=sales#agents");
  assert.equal(returnPathFrom("?next=%2Fmula-catalogue%2Fsales"), "/mula-catalogue/sales");
});

test("anything that could leave the site is dropped", () => {
  const attempts = [
    null, "", "mula-catalogue", "https://evil.example/x", "//evil.example", "/\\evil.example", "/\\/evil.example",
    "javascript:alert(1)", "/x\n//evil.example", "/x\u0000", "/" + "a".repeat(600),
  ];
  for (const raw of attempts) assert.equal(safeReturnPath(raw), "", String(raw));
  assert.equal(returnPathFrom("?next=https%3A%2F%2Fevil.example"), "");
  assert.equal(returnPathFrom(""), "");
});

test("login and register links come back to the page", () => {
  assert.equal(accountHref("login", "/mula-catalogue/sales"), "/login?next=%2Fmula-catalogue%2Fsales");
  assert.equal(accountHref("register", "/mula-catalogue/sales"), "/register?next=%2Fmula-catalogue%2Fsales");
  assert.equal(accountHref("login", "//evil.example"), "/login");
});
