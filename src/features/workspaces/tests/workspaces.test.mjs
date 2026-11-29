import assert from "node:assert/strict";
import test from "node:test";
import {
  WORKSPACE_NAME, countIssues, displayName, issueLabel, originLabel, progressLabel, slugify, stageLabel, statusLabel,
  workspaceChatHref, workspaceError, workspaceHref, workspaceSuggestions, workspacesHref, zipProblem,
} from "../services/workspaces.ts";

test("workspace names are the server's safe names", () => {
  for (const good of ["weekly-sales-report", "a", "x1"]) assert.ok(WORKSPACE_NAME.test(good), good);
  for (const bad of ["", "-x", "Workspace", "a_b", "a/b", "..", "a b", "x".repeat(65)]) assert.ok(!WORKSPACE_NAME.test(bad), bad);
});

test("a typed name becomes a folder name the server accepts", () => {
  assert.equal(slugify("Weekly sales report"), "weekly-sales-report");
  assert.equal(slugify("  Café Orders!! 2026 "), "cafe-orders-2026");
  assert.equal(slugify("---"), "");
  assert.equal(slugify("ñ"), "n");
  const long = slugify("word ".repeat(30));
  assert.ok(long.length <= 64 && WORKSPACE_NAME.test(long) && !long.endsWith("-"), long);
  for (const typed of ["Weekly sales report", "A/B test", "x"]) assert.ok(WORKSPACE_NAME.test(slugify(typed)), typed);
});

test("names and stages read like titles", () => {
  assert.equal(displayName("weekly-sales-report"), "Weekly Sales Report");
  assert.equal(stageLabel("01-collect"), "01 Collect");
  assert.equal(stageLabel("04-questionnaire-design"), "04 Questionnaire Design");
  assert.equal(stageLabel("02_old_style"), "02 Old Style");
  assert.equal(stageLabel("misc"), "misc");
});

test("a run's progress in words", () => {
  const stage = (complete) => ({ stage: "01-x", complete, files: [] });
  assert.equal(progressLabel([]), "");
  assert.equal(progressLabel([stage(false), stage(false)]), "Not started");
  assert.equal(progressLabel([stage(true), stage(false), stage(false)]), "1 of 3 stages done");
  assert.equal(progressLabel([stage(true), stage(true)]), "All stages done");
});

test("issue counts name problems before warnings; status reads as a word", () => {
  assert.equal(issueLabel({ errors: 0, warnings: 0 }), "");
  assert.equal(issueLabel({ errors: 1, warnings: 3 }), "1 problem");
  assert.equal(issueLabel({ errors: 2, warnings: 0 }), "2 problems");
  assert.equal(issueLabel({ errors: 0, warnings: 1 }), "1 warning");
  assert.deepEqual(countIssues([{ level: "error" }, { level: "warning" }, { level: "warning" }]), { errors: 1, warnings: 2 });
  assert.equal(statusLabel("draft"), "Draft");
  assert.equal(statusLabel("ready"), "Ready");
});

test("uploads are checked before they are sent", () => {
  assert.equal(zipProblem({ name: "workspace.zip", size: 1200 }), "");
  assert.equal(zipProblem({ name: "WORKSPACE.ZIP", size: 1200 }), "");
  assert.notEqual(zipProblem({ name: "workspace.tar", size: 1200 }), "");
  assert.notEqual(zipProblem({ name: "workspace.zip", size: 0 }), "");
  assert.notEqual(zipProblem({ name: "workspace.zip", size: 5_000_001 }), "");
});

test("where a workspace came from", () => {
  assert.equal(originLabel(null), "This project");
  assert.equal(originLabel(3), "V3 · In your inventory");
});

test("each kind of chat offers its own starters", () => {
  const build = workspaceSuggestions("build", "draft");
  const edit = workspaceSuggestions("build", "ready");
  const run = workspaceSuggestions("run", "ready");
  assert.ok(build[0].text.includes("discovery"));
  assert.ok(edit[0].text.includes("change"));
  assert.ok(run[0].text.includes("stage 01"));
  for (const item of [...build, ...edit, ...run]) assert.ok(item.title && item.text);
});

test("links stay inside the project", () => {
  const project = "77079132-7f7b-4675-9e4e-26d990554c6e";
  assert.equal(workspacesHref(project), `/projects/${project}/workspaces`);
  assert.equal(workspaceHref(project, "weekly-sales-report"), `/projects/${project}/workspaces/weekly-sales-report`);
  assert.equal(workspaceChatHref(project, "weekly-sales-report", "new"), `/projects/${project}/workspaces/weekly-sales-report/chats/new`);
  assert.equal(workspaceChatHref(project, "weekly-sales-report", "new", true), `/projects/${project}/workspaces/weekly-sales-report/chats/new?build=1`);
  const existing = "a".repeat(32);
  assert.equal(workspaceChatHref(project, "weekly-sales-report", existing, true), `/projects/${project}/workspaces/weekly-sales-report/chats/${existing}`,
    "an existing chat already knows its kind");
});

test("server failures keep the validator's findings", async () => {
  const shaped = new Response(JSON.stringify({ detail: { message: "This workspace has problems.", issues: [
    { level: "error", path: "SKILL.md", check: "name", message: "bad name" }, { junk: true },
  ] } }), { status: 422 });
  const error = await workspaceError(shaped, "fallback");
  assert.equal(error.message, "This workspace has problems.");
  assert.equal(error.issues.length, 1);
  const clash = await workspaceError(new Response(JSON.stringify({ detail: { message: "Already there.", clashes: ["CLAUDE.md", 4] } }), { status: 409 }), "fallback");
  assert.deepEqual(clash.clashes, ["CLAUDE.md"]);
  const plain = await workspaceError(new Response(JSON.stringify({ detail: "Only the project owner can do that." }), { status: 403 }), "fallback");
  assert.equal(plain.message, "Only the project owner can do that.");
  assert.equal((await workspaceError(new Response("<html>", { status: 502 }), "fallback")).message, "fallback");
  assert.equal((await workspaceError(new Response("{}", { status: 401 }), "fallback")).message, "Your session expired. Sign in again.");
});
