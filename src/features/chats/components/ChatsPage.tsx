"use client";

import { useEffect, useState } from "react";
import { AccountForm } from "@/features/auth";
import { Icon, ProjectSwitcher, Sidebar } from "@/common/components";
import { useProjectId } from "@/common/hooks/useProjectId";
import { FolderPanel } from "@/features/claude";
import { projectPath } from "@/common/services/project";
import type { ChatSummary } from "../types";
import { chatHref, formatChatDate, listChats, messageCount, NEW_CHAT } from "../services/chats";
import "../chats.css";

/** The project's chats: start a new one, or open a past one. */
export default function ChatsPage() {
  const projectId = useProjectId();
  const [account, setAccount] = useState<{ username: string } | null>(null);
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load(signal?: AbortSignal) {
    setError("");
    const response = await fetch("/api/auth/me", { cache: "no-store", signal });
    if (response.status === 401) { setAccount(null); return; }
    if (!response.ok) throw new Error("Could not open your chats. Please retry.");
    const user = await response.json();
    const list = await listChats(signal);
    if (list.runtime === "hermes") {
      // This project's chat is the single conversation, not a list: open it. Keep the loading
      // screen up while the browser moves on.
      window.location.replace(projectPath(projectId, ""));
      return;
    }
    setChats(list.chats);
    setAccount(user);
  }

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).catch((failure: Error) => {
      if (!controller.signal.aborted) setError(failure.message);
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
    // Loads once per project.
  }, [projectId]);

  async function signOut() {
    const response = await fetch("/api/auth/logout", { method: "POST" });
    if (!response.ok) { setError("Could not sign out. Please retry."); return; }
    window.location.assign("/login");
  }

  if (loading) return <main className="account-screen"><p role="status"><span className="shimmer">Opening your chats…</span></p></main>;
  if (!account && error) return <main className="account-screen"><div><p role="alert">{error}</p><button className="account-submit" onClick={() => window.location.reload()}>Retry</button></div></main>;
  if (!account) return <AccountForm onSignedIn={() => load()} />;

  return <div className="chats-shell">
    <Sidebar active="workspace" username={account.username} onSignOut={signOut} />
    <main className="chats-main">
      <header className="topbar"><ProjectSwitcher section="/chats" /><div className="topbar-actions"><button className="mobile-signout icon-button" aria-label="Sign out" onClick={signOut}><Icon name="exit" /></button></div></header>
      <div className="chats-content">
        <div className="chats-intro">
          <h1>Chats</h1>
          <p>Choose a chat in this project or start a new one.</p>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <FolderPanel />
        <ul className="chats-grid" aria-label="Chats">
          <li>
            <a className="chats-card chats-new" href={chatHref(projectId, NEW_CHAT)}>
              <span className="chats-kind">New chat</span>
              <strong className="chats-title">Start New Chat</strong>
              <span className="chats-meta">Open draft workspace</span>
            </a>
          </li>
          {chats.map((chat) => <li key={chat.id}>
            <a className="chats-card" href={chatHref(projectId, chat.id)}>
              <span className="chats-kind">Chat</span>
              <strong className="chats-title">{chat.title}</strong>
              <span className="chats-meta">{formatChatDate(chat.updated_at)} · {messageCount(chat.message_count)}</span>
            </a>
          </li>)}
        </ul>
        {chats.length === 0 && <p className="chats-empty">No chats yet. Start one and it will appear here.</p>}
      </div>
    </main>
  </div>;
}
