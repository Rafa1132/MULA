"use client";

// The workspace's first screen: the shared chat screen (features/chat) with the owner's assistant,
// plus what only the workspace has: the entrance and a cue down to the projects. The chat opens at
// once for everyone. A new account's welcome is shown as the first chat line, without sound: there
// is no "Tap to begin" gate any more.
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { ChatStage, useChatComposer } from "@/features/chat";
import { AssistantPanel } from "@/features/orchestrator";
import { fetchOnboarding, markWelcomeHeard } from "@/features/orchestrator/services/orchestrator";
import type { CreatedProject, OnboardingState } from "@/features/orchestrator/services/orchestrator";
import { entranceFor, entranceMs, mayFocusInput, takeEntranceSeen } from "../services/entry";
import type { Entrance } from "../services/entry";

type Props = {
  brand: ReactNode;
  account: ReactNode;
  onProjectCreated: (project: CreatedProject) => void;
};

const CHAT_INPUTS = "#assistant #onboarding-answer, #assistant #assistant-message";

function sessionStorageOrNull() {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

function matches(query: string) {
  return typeof window.matchMedia === "function" && window.matchMedia(query).matches;
}

/** Decided once, on the first render: the stage never re-plays its entrance during a visit. */
function initialEntrance(): Entrance {
  return entranceFor(matches("(prefers-reduced-motion: reduce)"), takeEntranceSeen(sessionStorageOrNull()));
}

/** Nothing has the focus yet, so moving it into the chat pulls it from nowhere. */
function focusIsFree() {
  const active = document.activeElement;
  return active === null || active === document.body;
}

export default function EntryStage({ brand, account, onProjectCreated }: Props) {
  const [entrance] = useState(initialEntrance);
  const [onboarding, setOnboarding] = useState<OnboardingState | null>(null);
  const [loadError, setLoadError] = useState("");
  const [entered, setEntered] = useState(entrance === "none");
  const composer = useChatComposer();

  useEffect(() => {
    fetchOnboarding()
      .then((state) => {
        setOnboarding(state);
        // A new account's welcome goes straight into the chat as text; marking it heard makes the
        // server add it, and it never comes back as a gate.
        if (state.welcome_pending) markWelcomeHeard().then(setOnboarding).catch(() => undefined);
      })
      .catch((failure) => { if (failure instanceof Error) setLoadError(failure.message); });
  }, []);

  // The chat is ready once the entrance has played (at once under reduced motion).
  useEffect(() => {
    if (entered) return;
    const timer = window.setTimeout(() => setEntered(true), entranceMs(entrance));
    return () => window.clearTimeout(timer);
  }, [entered, entrance]);

  // Focus moves into the chat input once the stage is ready, unless the owner has already put it
  // somewhere (e.g. tabbed to a project during the entrance), so it is never pulled away.
  const ready = entered && onboarding !== null;
  useEffect(() => {
    if (!ready || !focusIsFree()) return;
    if (!mayFocusInput(matches("(pointer: coarse)"))) return;
    // The input renders with the chat; wait a frame for it.
    requestAnimationFrame(() => document.querySelector<HTMLElement>(CHAT_INPUTS)?.focus());
  }, [ready]);

  let assistantName = "Operator";
  if (onboarding) assistantName = onboarding.assistant_name;

  return <ChatStage id="assistant" className="entry-stage" entrance={entrance} composer={composer} name={assistantName} title="Your workspace"
    start={brand} end={account}
    footer={<a className="entry-cue" href="#projects">Your projects <span aria-hidden="true">↓</span></a>}>
    {loadError && <p className="error" role="alert">{loadError}</p>}
    {!loadError && onboarding === null && <p role="status"><span className="shimmer">Opening your assistant…</span></p>}
    {onboarding !== null && <AssistantPanel state={onboarding} onChange={setOnboarding} composer={composer} onProjectCreated={onProjectCreated} />}
  </ChatStage>;
}
