import assert from "node:assert/strict";
import test from "node:test";
import { AssistantError, answerQuestion, confirmSummary, fetchOnboarding, onboardingTranscript, saveAssistantSettings } from "../services/orchestrator.ts";

const BASE = {
  status: "active", finished: null, greeting: "Hi, I'm Mula.",
  questions: [
    { id: "name", question: "What should I call you?", placeholder: "" },
    { id: "business", question: "What does your business do?", placeholder: "" },
    { id: "help", question: "What would you like help with first?", placeholder: "" },
    { id: "style", question: "How do you like answers?", placeholder: "" },
  ],
  about: { name: "Rafa", business: null, help: null, style: null },
  personality: null, personality_options: {},
};

test("the transcript shows the greeting and each question already passed, with its answer or Skipped", () => {
  assert.deepEqual(onboardingTranscript({ ...BASE, step: "name" }), [{ from: "assistant", text: "Hi, I'm Mula." }]);
  assert.deepEqual(onboardingTranscript({ ...BASE, step: "help" }).slice(1), [
    { from: "assistant", text: "What should I call you?" },
    { from: "user", text: "Rafa" },
    { from: "assistant", text: "What does your business do?" },
    { from: "user", text: "Skipped", skipped: true },
  ]);
  assert.equal(onboardingTranscript({ ...BASE, step: "summary" }).length, 9);
});

test("calls send JSON without the project header and surface the server's reason", async (context) => {
  const calls = [];
  context.mock.method(globalThis, "fetch", async (url, options) => {
    calls.push([url, options]);
    if (url === "/api/onboarding/answer") return Response.json({ detail: "Email addresses and phone numbers are not kept in your profile." }, { status: 422 });
    return Response.json({ ...BASE, step: "name" });
  });
  assert.equal((await fetchOnboarding()).step, "name");
  await assert.rejects(answerQuestion("business", "me@example.com"), (error) => error instanceof AssistantError && error.status === 422 && /Email addresses/.test(error.message));
  assert.deepEqual(JSON.parse(calls[1][1].body), { step: "business", answer: "me@example.com" });
  assert.equal(calls[1][1].headers["X-Mula-Project"], undefined);
  await confirmSummary(null);
  assert.deepEqual(JSON.parse(calls[2][1].body), { about: null });
});

const NAMED = {
  ...BASE,
  questions: [{ id: "assistant_name", question: "What would you like to call me?", placeholder: "" }, ...BASE.questions],
  assistant_name: "Operator", assistant_name_given: false,
};

test("the assistant's name is the first question; a skipped name shows as Skipped, a given one as the answer", () => {
  assert.deepEqual(onboardingTranscript({ ...NAMED, step: "name" }).slice(1), [
    { from: "assistant", text: "What would you like to call me?" },
    { from: "user", text: "Skipped", skipped: true },
  ]);
  assert.deepEqual(onboardingTranscript({ ...NAMED, step: "name", assistant_name: "Sari", assistant_name_given: true }).slice(1, 3), [
    { from: "assistant", text: "What would you like to call me?" },
    { from: "user", text: "Sari" },
  ]);
  assert.equal(onboardingTranscript({ ...NAMED, step: "assistant_name" }).length, 1);
});

test("saving the assistant's name sends only the name and surfaces the server's reason", async (context) => {
  const calls = [];
  context.mock.method(globalThis, "fetch", async (url, options) => {
    calls.push([url, options]);
    return Response.json({ detail: "Use letters, numbers and spaces." }, { status: 422 });
  });
  await assert.rejects(saveAssistantSettings("a: b"), (error) => error instanceof AssistantError && error.status === 422 && /letters/.test(error.message));
  assert.equal(calls[0][0], "/api/orchestrator/assistant");
  assert.equal(calls[0][1].method, "PUT");
  assert.deepEqual(JSON.parse(calls[0][1].body), { name: "a: b" });
});
