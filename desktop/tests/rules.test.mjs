import assert from "node:assert/strict";
import { join } from "node:path";
import { test } from "node:test";
import { forbiddenReason } from "../scripts/build-web.mjs";
import {
  checkRemoteUrl, isAppUrl, isExternalWebUrl, permissionAllowed, statusPageHtml,
} from "../src/rules.mjs";

const APP = "http://127.0.0.1:37210";

test("the backend must be HTTPS, or plain HTTP on this computer", () => {
  assert.equal(checkRemoteUrl("https://mula.example.com/"), "https://mula.example.com");
  assert.equal(checkRemoteUrl("http://127.0.0.1:8000"), "http://127.0.0.1:8000");
  assert.throws(() => checkRemoteUrl("http://mula.example.com"));
  assert.throws(() => checkRemoteUrl("https://mula.example.com/path"));
  assert.throws(() => checkRemoteUrl("file:///etc/passwd"));
});

test("only the app's own origin, port included, counts as the app", () => {
  assert.equal(isAppUrl(`${APP}/chats`, APP), true);
  assert.equal(isAppUrl("http://127.0.0.1:3000/chats", APP), false);
  assert.equal(isAppUrl("https://evil.example/", APP), false);
  assert.equal(isAppUrl("not a url", APP), false);
  // Before the web app runs, nothing is the app.
  assert.equal(isAppUrl(`${APP}/`, null), false);
});

test("only ordinary web addresses open in the browser", () => {
  assert.equal(isExternalWebUrl("https://docs.example.com"), true);
  assert.equal(isExternalWebUrl("http://example.com"), true);
  assert.equal(isExternalWebUrl("file:///Applications"), false);
  assert.equal(isExternalWebUrl("javascript:alert(1)"), false);
  assert.equal(isExternalWebUrl("smb://server/share"), false);
});

test("the microphone and clipboard are allowed for the app only", () => {
  assert.equal(permissionAllowed("media", `${APP}/chats`, APP, ["audio"]), true);
  assert.equal(permissionAllowed("clipboard-sanitized-write", `${APP}/`, APP), true);
  // No camera, no screen, nothing from another origin, no other permission.
  assert.equal(permissionAllowed("media", `${APP}/`, APP, ["audio", "video"]), false);
  assert.equal(permissionAllowed("media", `${APP}/`, APP, []), false);
  assert.equal(permissionAllowed("media", "https://evil.example/", APP, ["audio"]), false);
  assert.equal(permissionAllowed("geolocation", `${APP}/`, APP), false);
  assert.equal(permissionAllowed("notifications", `${APP}/`, APP), false);
});

test("the status page escapes its message", () => {
  const html = statusPageHtml("<img src=x onerror=alert(1)>", true);
  assert.ok(!html.includes("<img"));
  assert.ok(html.includes("&lt;img src=x onerror=alert(1)&gt;"));
  assert.ok(html.includes("Mula couldn"));
});

test("secrets, the backend and local state never ship in the web build", () => {
  assert.notEqual(forbiddenReason(".env"), null);
  assert.notEqual(forbiddenReason(".env.postgres"), null);
  assert.notEqual(forbiddenReason(join("server", ".env")), null);
  assert.notEqual(forbiddenReason(join("server", "src", "main.py")), null);
  assert.notEqual(forbiddenReason(join(".runtime", "connect", "el.key")), null);
  assert.notEqual(forbiddenReason(join("public", "cert.pem")), null);
  assert.equal(forbiddenReason("server.js"), null);
  assert.equal(forbiddenReason(join(".next", "static", "chunks", "app.js")), null);
  assert.equal(forbiddenReason(join("node_modules", "next", "package.json")), null);
});
