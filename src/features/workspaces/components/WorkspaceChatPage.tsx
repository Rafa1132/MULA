"use client";

import { useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "next/navigation";
import { ProjectChat } from "@/features/project";
import { useProjectId } from "@/common/hooks/useProjectId";
import { NEW_CHAT } from "@/features/chats/services/chats";
import type { ChatKind, StageStatus, WorkspaceRun, WorkspaceStatus } from "../types";
import { getWorkspace, getWorkspaceRun, statusLabel, workspaceChatHref, workspaceSuggestions } from "../services/workspaces";
import { StageStrip } from "./StageStrip";

// The harness's stages, shown before a new build chat's first message makes its folder.
const HARNESS_STAGES = ["01-discovery", "02-mapping", "03-scaffolding", "04-questionnaire-design", "05-validation"];

/**
 * /projects/<id>/workspaces/<name>/chats/<chatId|new>[?build=1]: one chat with a workspace. A run
 * chat runs its stages; a build chat (?build=1 when new) builds or edits it with Mula's harness. The
 * chat itself is the project chat; above the composer, the stages and the workspace's status.
 */
export default function WorkspaceChatPage() {
  const params = useParams<{ workspace?: string; chatId?: string }>();
  const search = useSearchParams();
  const projectId = useProjectId();
  const name = params?.workspace ?? "";
  const chatParam = params?.chatId ?? NEW_CHAT;
  // A new chat's kind comes from the address; an existing chat's from the server (below).
  let startKind: ChatKind = "run";
  if (chatParam === NEW_CHAT && search?.get("build") === "1") startKind = "build";
  const [kind, setKind] = useState<ChatKind>(startKind);
  const [status, setStatus] = useState<WorkspaceStatus | null>(null);
  const [stageNames, setStageNames] = useState<string[]>([]);
  const [run, setRun] = useState<WorkspaceRun | null>(null);
  const [problem, setProblem] = useState("");
  const [ready, setReady] = useState(chatParam === NEW_CHAT);
  // The chat's id once it exists: the draft ("new") becomes a real chat with its first message.
  const latestChat = useRef(chatParam);

  async function refresh(id: string) {
    if (id === NEW_CHAT) return;
    try {
      const found = await getWorkspaceRun(id);
      setRun(found);
      setKind(found.kind);
      setStatus(found.status);
    } catch (failure) {
      // The chat itself still works; only the strip is out of date.
      if (failure instanceof Error) setProblem(failure.message);
    } finally {
      setReady(true);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    getWorkspace(name, controller.signal).then((detail) => {
      setStageNames(detail.stages);
      setStatus(detail.status);
    }).catch(() => undefined);
    void refresh(latestChat.current);
    return () => controller.abort();
    // Loads once per page; later updates come from the chat's callbacks.
  }, [name]);

  // Before the first message there is no folder yet, so every stage shows as not started.
  let planned = stageNames;
  if (kind === "build") planned = HARNESS_STAGES;
  let stages: StageStatus[] = planned.map((stage) => ({ stage, complete: false, files: [] }));
  if (run) stages = run.stages;

  let heading = "Run";
  if (kind === "build" && status === "draft") heading = "Building";
  if (kind === "build" && status === "ready") heading = "Editing";

  const banner = <div className="ws-run">
    <span className="ws-tag">{heading}{status && ` · ${statusLabel(status)}`}</span>
    <StageStrip stages={stages} />
    {run?.run_path && <span className="ws-muted">Folder: <code>{run.run_path}</code></span>}
    {kind === "build" && status === "ready" && <a className="ws-notice" href={workspaceChatHref(projectId, name, "new")}>Ready: start a run</a>}
    {problem && <span className="error" role="alert">{problem}</span>}
  </div>;

  // An existing chat waits for its kind, so it is never sent with the wrong one.
  if (!ready) return <main className="account-screen"><p role="status"><span className="shimmer">Opening your chat…</span></p></main>;

  return <ProjectChat chatId={params?.chatId} workspace={name} kind={kind} banner={banner}
    starters={workspaceSuggestions(kind, status ?? "draft")}
    onChatCreated={(id) => { latestChat.current = id; }}
    onReplyEnd={() => void refresh(latestChat.current)} />;
}
