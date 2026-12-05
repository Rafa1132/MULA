"use client";

import { useEffect, useState } from "react";
import { AccountForm } from "@/features/auth";
import type { AccountMode } from "@/features/auth";
import { returnPathFrom } from "../services/return-path";

// After signing in or registering, everyone starts at the workspace (where onboarding greets
// new accounts). Someone already signed in skips the form.
function toWorkspace() {
  window.location.assign("/workspace");
}

// A new account opens at the assistant, where onboarding starts; on a phone that section sits
// below the projects and would otherwise be off screen.
function toOnboarding() {
  window.location.assign("/workspace#assistant");
}

/**
 * Where to go once signed in. A page that sent the visitor here with `?next=` (such as a Catalogue
 * agent's "Log in to add") gets them back, so they can finish what they came for; onboarding still
 * greets a new account the next time it opens the workspace.
 */
function afterSignInFor(mode: AccountMode) {
  const next = returnPathFrom(window.location.search);
  if (next) return () => window.location.assign(next);
  if (mode === "register") return toOnboarding;
  return toWorkspace;
}

export default function AccountPage({ mode }: { mode: AccountMode }) {
  // Kept on the "Create an account" / "I already have an account" link. Read after mount, so the
  // server render and the first client render agree.
  const [switchQuery, setSwitchQuery] = useState("");

  useEffect(() => {
    const next = returnPathFrom(window.location.search);
    if (next) setSwitchQuery(`?next=${encodeURIComponent(next)}`);
    fetch("/api/auth/me", { cache: "no-store" })
      .then((response) => { if (response.ok) afterSignInFor("login")(); })
      .catch(() => undefined);
  }, []);
  // The return path is read when the form succeeds, not while rendering, for the same reason.
  return <AccountForm mode={mode} standalone switchQuery={switchQuery} onSignedIn={() => afterSignInFor(mode)()} />;
}
