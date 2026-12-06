"use client";

import { useEffect, useState } from "react";

/** Who is looking at a public page: still checking, nobody signed in, or a signed-in account. */
export type Viewer = { state: "checking" } | { state: "signed-out" } | { state: "signed-in"; username: string };

// One check per page load, shared by every component that asks (the top bar and the page itself),
// so a page makes a single /api/auth/me request however many parts need the answer.
let pending: Promise<Viewer> | null = null;

async function fetchViewer(): Promise<Viewer> {
  const response = await fetch("/api/auth/me", { cache: "no-store" });
  if (!response.ok) {
    // 401 means nobody is signed in. Any other failure (such as the API being down) is treated
    // the same way: the public pages then offer Log in, which reports the real problem if any.
    return { state: "signed-out" };
  }
  const account = await response.json();
  if (typeof account.username !== "string") return { state: "signed-out" };
  return { state: "signed-in", username: account.username };
}

function loadViewer() {
  if (pending === null) {
    pending = fetchViewer().catch(() => ({ state: "signed-out" }) as Viewer);
  }
  return pending;
}

/**
 * The current viewer. `initial` is what the server worked out while rendering (getViewer in
 * viewer-server.ts); when it already knows, that is used as is and no request is made. Otherwise
 * this is "checking" until the browser's own account check answers.
 */
export function useViewer(initial: Viewer = { state: "checking" }): Viewer {
  const [viewer, setViewer] = useState<Viewer>(initial);
  const known = initial.state !== "checking";
  useEffect(() => {
    if (known) return;
    let active = true;
    loadViewer().then((result) => { if (active) setViewer(result); });
    return () => { active = false; };
  }, [known]);
  return viewer;
}

/** Signs out, then reloads so every part of the page shows the signed-out view. */
export async function signOut() {
  const response = await fetch("/api/auth/logout", { method: "POST" });
  if (!response.ok) throw new Error("Could not sign out. Please try again.");
  window.location.reload();
}
