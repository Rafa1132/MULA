"use client";

import { useState } from "react";
import { useParams } from "next/navigation";
import { isOwner } from "@/features/claude";
import { formatChatDate, messageCount } from "@/features/chats/services/chats";
import type { WorkspaceChat, WorkspaceDetail } from "../types";
import {
  countIssues, displayName, downloadWorkspace, getWorkspace, issueLabel, originLabel, saveToInventory, statusLabel,
  workspaceChatHref, workspacesHref,
} from "../services/workspaces";
import { IssueList, StageStrip } from "./StageStrip";
import { Shell, usePageData } from "./shell";

/**
 * One workspace. A Draft shows its build chats and Continue building; a Ready one shows its runs,
 * Start a new run and Edit workspace. Save and download work for both.
 */
export default function WorkspaceDetailPage() {
  const params = useParams<{ workspace?: string }>();
  const name = params?.workspace ?? "";
  const [detail, setDetail] = useState<WorkspaceDetail | null>(null);
  const [showIssues, setShowIssues] = useState(false);
  const [working, setWorking] = useState(false);
  const [notice, setNotice] = useState("");
  const state = usePageData(async (signal) => {
    setDetail(await getWorkspace(name, signal));
  });

  async function act(work: () => Promise<string>) {
    setWorking(true);
    state.setError("");
    setNotice("");
    try {
      setNotice(await work());
    } catch (failure) {
      let message = "That didn't work. Please try again.";
      if (failure instanceof Error) message = failure.message;
      state.setError(message);
    } finally {
      setWorking(false);
    }
  }

  const projectId = state.projectId;
  let problems = "";
  if (detail) problems = issueLabel(countIssues(detail.issues));

  return <Shell state={state} loadingText="Opening the workspace…" section="/workspaces">
    <a className="text-button chat-all-link" href={workspacesHref(projectId)}>← Workspaces</a>
    {detail && <>
      <div className="chats-intro">
        <span className="chats-kind">Workspace · {statusLabel(detail.status)} · {originLabel(detail.inventory_version)}</span>
        <h1>{displayName(detail.name)}</h1>
        <p>{detail.description}</p>
      </div>
      <div className="ws-actions">
        {detail.status === "ready" && isOwner(detail.role) && <a className="ws-button ws-button-quiet" href={workspaceChatHref(projectId, detail.name, "new", true)}>Edit workspace</a>}
        {detail.status === "ready" && isOwner(detail.role) && <button className="ws-button ws-button-quiet" disabled={working} onClick={() => void act(async () => {
          const saved = await saveToInventory(detail.name);
          setDetail({ ...detail, inventory_version: saved.version });
          return `Saved to your inventory as V${saved.version}.`;
        })}>Save to my inventory</button>}
        <button className="ws-button ws-button-quiet" disabled={working} onClick={() => void act(async () => { await downloadWorkspace(detail.name, "project"); return ""; })}>Download .zip</button>
        {problems && <button className="text-button" aria-expanded={showIssues} onClick={() => setShowIssues(!showIssues)}>{problems}</button>}
      </div>
      {state.error && <p className="error" role="alert">{state.error}</p>}
      {notice && <p className="ws-notice" role="status">{notice}</p>}
      {showIssues && <IssueList issues={detail.issues} />}
      {detail.status === "draft" && <DraftView detail={detail} projectId={projectId} />}
      {detail.status === "ready" && <ReadyView detail={detail} projectId={projectId} />}
    </>}
  </Shell>;
}

function DraftView({ detail, projectId }: { detail: WorkspaceDetail; projectId: string }) {
  const owner = isOwner(detail.role);
  // The newest build chat carries on; with none yet, a new one starts.
  let continueHref = workspaceChatHref(projectId, detail.name, "new", true);
  if (detail.builds.length > 0) continueHref = workspaceChatHref(projectId, detail.name, detail.builds[0].id);
  return <>
    <p className="ws-muted">This workspace is a Draft. Build it in a chat; once it passes Mula&apos;s checks it turns Ready and you can start runs.</p>
    <ul className="chats-grid" aria-label="Build chats">
      {owner && <li>
        <a className="chats-card chats-new" href={continueHref}>
          <span className="chats-kind">Build</span>
          <strong className="chats-title">Continue building</strong>
          <span className="chats-meta">With the workspace harness</span>
        </a>
      </li>}
      <li>
        <div className="chats-card chats-new ws-disabled" aria-disabled="true">
          <span className="chats-kind">New run</span>
          <strong className="chats-title">Start a new run</strong>
          <span className="chats-meta">Finish building first</span>
        </div>
      </li>
      {detail.builds.map((chat) => <ChatCard key={chat.id} chat={chat} label="Build" href={workspaceChatHref(projectId, detail.name, chat.id)} />)}
    </ul>
  </>;
}

function ReadyView({ detail, projectId }: { detail: WorkspaceDetail; projectId: string }) {
  return <>
    <ul className="chats-grid" aria-label="Runs">
      <li>
        <a className="chats-card chats-new" href={workspaceChatHref(projectId, detail.name, "new")}>
          <span className="chats-kind">New chat</span>
          <strong className="chats-title">Start a new run</strong>
          <span className="chats-meta">{detail.stages.length} stages</span>
        </a>
      </li>
      {detail.chats.map((chat) => <ChatCard key={chat.id} chat={chat} label="Run" href={workspaceChatHref(projectId, detail.name, chat.id)} />)}
    </ul>
    {detail.builds.length > 0 && <>
      <h2 className="ws-subhead">Build and edit chats</h2>
      <ul className="chats-grid" aria-label="Build chats">
        {detail.builds.map((chat) => <ChatCard key={chat.id} chat={chat} label="Build" href={workspaceChatHref(projectId, detail.name, chat.id)} />)}
      </ul>
    </>}
  </>;
}

function ChatCard({ chat, label, href }: { chat: WorkspaceChat; label: string; href: string }) {
  return <li>
    <a className="chats-card" href={href}>
      <span className="chats-kind">{label}</span>
      <strong className="chats-title">{chat.title}</strong>
      <StageStrip stages={chat.stages} />
      <span className="chats-meta">{formatChatDate(chat.updated_at)} · {messageCount(chat.message_count)}</span>
    </a>
  </li>;
}
