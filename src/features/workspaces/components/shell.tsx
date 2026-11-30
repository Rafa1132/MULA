"use client";

import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { AccountForm } from "@/features/auth";
import { Icon, ProjectSwitcher, Sidebar } from "@/common/components";
import { useProjectId } from "@/common/hooks/useProjectId";
import { projectPath } from "@/common/services/project";
import { chatRuntime } from "../services/workspaces";
import "@/features/chats/chats.css";
import "../workspaces.css";

type Account = { username: string };

/**
 * Loads the signed-in account, then the page's own data (`load`). Reloads when the project changes.
 * `load` failing shows its message with a Retry button; a 401 shows the sign-in form.
 */
export function usePageData(load: (signal?: AbortSignal) => Promise<void>) {
  const projectId = useProjectId();
  const [account, setAccount] = useState<Account | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function loadAll(signal?: AbortSignal) {
    setError("");
    const response = await fetch("/api/auth/me", { cache: "no-store", signal });
    if (response.status === 401) { setAccount(null); return; }
    if (!response.ok) throw new Error("Could not load your account. Please retry.");
    const user = await response.json();
    await load(signal);
    setAccount(user);
  }

  function start(signal?: AbortSignal) {
    setLoading(true);
    loadAll(signal).catch((failure: Error) => {
      if (!signal?.aborted) setError(failure.message);
    }).finally(() => { if (!signal?.aborted) setLoading(false); });
  }

  useEffect(() => {
    const controller = new AbortController();
    start(controller.signal);
    return () => controller.abort();
    // Loads once per project.
  }, [projectId]);

  return { projectId, account, loading, error, setError, reload: () => start() };
}

async function signOut() {
  const response = await fetch("/api/auth/logout", { method: "POST" });
  if (response.ok) window.location.assign("/login");
}

type ShellProps = {
  state: ReturnType<typeof usePageData>;
  loadingText: string;
  // The project switcher keeps this section when moving to another project.
  section: string;
  children: ReactNode;
};

/** The page frame the workspace pages share: loading, failure and sign-in screens, then sidebar and topbar. */
export function Shell({ state, loadingText, section, children }: ShellProps) {
  if (state.loading) return <main className="account-screen"><p role="status"><span className="shimmer">{loadingText}</span></p></main>;
  if (!state.account && state.error) {
    return <main className="account-screen"><div><p role="alert">{state.error}</p><button className="account-submit" onClick={state.reload}>Retry</button></div></main>;
  }
  if (!state.account) return <AccountForm onSignedIn={state.reload} />;
  let active: "workspaces" | "inventory" | "team" = "workspaces";
  if (section === "/inventory") active = "inventory";
  if (section === "/team") active = "team";
  return <div className="chats-shell">
    <Sidebar active={active} username={state.account.username} onSignOut={signOut} />
    <main className="chats-main">
      <header className="topbar"><ProjectSwitcher section={section} /><div className="topbar-actions"><button className="mobile-signout icon-button" aria-label="Sign out" onClick={signOut}><Icon name="exit" /></button></div></header>
      <div className="chats-content">{children}</div>
    </main>
  </div>;
}

/**
 * Shows `claude` when the server runs Claude Code chats, and `hermes` otherwise (the pages before
 * workspaces). If the mode can't be read, the Hermes page shows: it reports its own errors.
 */
export function ModeSwitch({ claude, hermes }: { claude: ReactNode; hermes: ReactNode }) {
  const projectId = useProjectId();
  const [runtime, setRuntime] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    chatRuntime(controller.signal).then(setRuntime).catch(() => {
      if (!controller.signal.aborted) setRuntime("hermes");
    });
    return () => controller.abort();
  }, [projectId]);

  if (runtime === "") return <main className="account-screen"><p role="status"><span className="shimmer">Opening…</span></p></main>;
  if (runtime === "claude-code") return <>{claude}</>;
  return <>{hermes}</>;
}

/** Sends the browser to another page of this project, keeping the loading screen up meanwhile. */
export function GoTo({ path }: { path: string }) {
  const projectId = useProjectId();
  useEffect(() => {
    if (projectId) window.location.replace(projectPath(projectId, path));
  }, [projectId, path]);
  return <main className="account-screen"><p role="status"><span className="shimmer">Opening…</span></p></main>;
}
