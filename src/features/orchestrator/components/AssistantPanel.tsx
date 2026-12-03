"use client";
import { useState } from "react";
import type { ChatComposerState } from "@/features/chat";
import OnboardingChat from "./OnboardingChat";
import type { OnboardingState } from "../services/orchestrator";

type Props = {
  state: OnboardingState;
  onChange: (state: OnboardingState) => void;
  composer: ChatComposerState;
};

/**
 * The assistant's panel on the workspace: onboarding while it runs. The account-level chat was
 * removed with the Mula runtime (2026-12-03), so afterwards it points to the projects, where chats
 * run. The onboarding state and the shared composer come from the page (EntryStage).
 */
export default function AssistantPanel({ state, onChange, composer }: Props) {
  // Set when onboarding ends during this visit, to thank the owner instead of starting cold.
  const [justFinished, setJustFinished] = useState<"completed" | "skipped" | null>(null);

  function update(next: OnboardingState) {
    if (next.status === "done" && state.status === "active") setJustFinished(next.finished);
    onChange(next);
  }

  if (state.status === "active") return <OnboardingChat state={state} onChange={update} composer={composer} />;

  let notice = "";
  if (justFinished === "completed") {
    notice = "Thanks, you're all set. I've saved this to your profile; change it any time in Settings.";
    if (state.about.name) notice = `Thanks, ${state.about.name}, you're all set. I've saved this to your profile; change it any time in Settings.`;
  }
  if (justFinished === "skipped") notice = "No problem. Everything works without it, and you can answer the questions any time from Settings.";
  return <div className="chat-body">
    {notice && <p className="chat-notice" role="status">{notice}</p>}
    <p className="chat-notice">Open a project below to start a chat.</p>
  </div>;
}
