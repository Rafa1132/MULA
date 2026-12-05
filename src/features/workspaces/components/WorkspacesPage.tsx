"use client";

import { useEffect, useRef, useState } from "react";
import { isOwner } from "@/features/claude";
import type { InventoryWorkspace, Issue, WorkspaceList } from "../types";
import {
  MAX_DESCRIPTION, WorkspaceError, addFromInventory, createWorkspace, displayName, issueLabel, listInventory, listWorkspaces,
  originLabel, setUpTemplate, slugify, statusLabel, uploadWorkspace, workspaceChatHref, workspaceHref,
} from "../services/workspaces";
import { AgentSetup } from "./AgentSetup";
import { IssueList } from "./StageStrip";
import { Shell, usePageData } from "./shell";

/** Workspaces in Claude Code mode: the project's ICM workspaces, and the ways to add one. */
export default function WorkspacesPage() {
  const [list, setList] = useState<WorkspaceList | null>(null);
  const [inventory, setInventory] = useState<InventoryWorkspace[] | null>(null);
  const [issues, setIssues] = useState<Issue[]>([]);
  const [working, setWorking] = useState(false);
  const [notice, setNotice] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const state = usePageData(async (signal) => { setList(await listWorkspaces(signal)); });

  // Runs an owner action, shows what the server said if it failed, and reloads the list.
  async function act(work: () => Promise<string>) {
    setWorking(true);
    state.setError("");
    setIssues([]);
    setNotice("");
    try {
      setNotice(await work());
      setList(await listWorkspaces());
    } catch (failure) {
      let message = "That didn't work. Please try again.";
      if (failure instanceof Error) message = failure.message;
      state.setError(message);
      if (failure instanceof WorkspaceError) {
        setIssues(failure.issues);
        if (failure.clashes.length > 0) state.setError(`${message} Already there: ${failure.clashes.join(", ")}`);
      }
    } finally {
      setWorking(false);
    }
  }

  async function openInventory() {
    await act(async () => {
      setInventory((await listInventory()).workspaces);
      return "";
    });
  }

  function upload(file: File | undefined) {
    if (!file) return;
    void act(async () => {
      const saved = await uploadWorkspace(file, true);
      return `${displayName(saved.name)} was saved to your inventory as V${saved.version} and added to this project.`;
    });
  }

  const [agentSetup, setAgentSetup] = useState(false);
  // "Add an agent → Create new" on the account page links here with ?new=agent. Read after mount, so
  // the server and first client render agree.
  const [askedForNew, setAskedForNew] = useState(false);
  useEffect(() => {
    setAskedForNew(new URLSearchParams(window.location.search).get("new") === "agent");
  }, []);
  const owner = list !== null && isOwner(list.role);
  const projectId = state.projectId;

  return <Shell state={state} loadingText="Opening your agents…" section="/workspaces">
    <div className="chats-intro">
      <h1>Agents</h1>
      <p>Each agent is one workflow with numbered stages. Open one to work with it; every chat is one run.</p>
    </div>
    {list && <div className="ws-actions" aria-label="Add an agent">
      {owner && <>
        <button className="ws-button ws-button-quiet" onClick={() => void openInventory()} disabled={working}>Add from inventory</button>
        <button className="ws-button ws-button-quiet" onClick={() => fileInput.current?.click()} disabled={working}>Upload .zip</button>
        <input ref={fileInput} type="file" accept=".zip,application/zip" hidden onChange={(event) => { upload(event.target.files?.[0]); event.target.value = ""; }} />
      </>}
      <button className="ws-button ws-button-quiet" aria-expanded={agentSetup} onClick={() => setAgentSetup(!agentSetup)}>Connect a coding agent</button>
    </div>}
    {agentSetup && <AgentSetup projectId={projectId} onClose={() => setAgentSetup(false)} />}
    {askedForNew && list && !owner && <p className="ws-notice" role="status">Only the project&apos;s owner can create agents here. Ask them, or create the agent in a project of your own.</p>}
    {owner && list && !list.template && <div className="ws-panel">
      {askedForNew && <p><strong>One step before your new agent:</strong> set up ICM in this project. The new-agent form opens once it&apos;s done.</p>}
      <p>This project uses your folder <code>{list.folder.path}</code>. Mula hasn&apos;t added its ICM files (AGENTS.md, CLAUDE.md and the agent builder) there, so new agents can&apos;t be built yet.</p>
      <button className="ws-button ws-button-quiet" disabled={working} onClick={() => void act(async () => { await setUpTemplate(); return "The ICM files were added to your folder."; })}>Set up ICM here</button>
    </div>}
    {state.error && <p className="error" role="alert">{state.error}</p>}
    <IssueList issues={issues} />
    {notice && <p className="ws-notice" role="status">{notice}</p>}
    {inventory && <div className="ws-panel">
      <div className="ws-panel-head"><strong>Your inventory</strong><button className="text-button" onClick={() => setInventory(null)}>Close</button></div>
      {inventory.length === 0 && <p className="chats-empty">Your inventory is empty. Save an agent from its page to keep a copy.</p>}
      <ul className="ws-rows">
        {inventory.map((item) => <li key={item.name}>
          <span><strong>{displayName(item.name)}</strong> <span className="ws-tag">V{item.version}</span><br /><span className="ws-muted">{item.description}</span></span>
          <button className="ws-button ws-button-quiet" disabled={working} onClick={() => void act(async () => {
            await addFromInventory(item.name);
            setInventory(null);
            return `${displayName(item.name)} was added to this project.`;
          })}>Add</button>
        </li>)}
      </ul>
    </div>}
    {list && <ul className="chats-grid" aria-label="Agents">
      {owner && <li><NewWorkspaceCard projectId={projectId} canBuild={list.template} openOnLoad={askedForNew} /></li>}
      {list.workspaces.map((workspace) => {
        const problems = issueLabel(workspace.issues);
        let chats = `${workspace.chats} runs`;
        if (workspace.chats === 1) chats = "1 run";
        let stages = `${workspace.stages.length} stages`;
        if (workspace.status === "draft" && workspace.stages.length === 0) stages = "Being built";
        let meta = `${stages} · ${chats}`;
        // A Draft always has problems; that is what Draft means, so they aren't repeated here.
        if (problems && workspace.status === "ready") meta += ` · ${problems}`;
        return <li key={workspace.name}>
          <a className={`chats-card ws-status-${workspace.status}`} href={workspaceHref(projectId, workspace.name)}>
            <span className="chats-kind">Agent · {statusLabel(workspace.status)}</span>
            <strong className="chats-title">{displayName(workspace.name)}</strong>
            <span className="ws-description">{workspace.description}</span>
            <span className="ws-tag">{originLabel(workspace.inventory_version)}</span>
            <span className="chats-meta">{meta}</span>
          </a>
        </li>;
      })}
    </ul>}
    {list && list.workspaces.length === 0 && !owner && <p className="chats-empty">No agents yet. The project owner can create one.</p>}
  </Shell>;
}

/**
 * The dashed first card: a button that opens a small form (name, and what it's for). Creating makes
 * a Draft workspace and opens its first build chat, where the harness fills in the stages.
 */
function NewWorkspaceCard({ projectId, canBuild, openOnLoad }: { projectId: string; canBuild: boolean; openOnLoad: boolean }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [description, setDescription] = useState("");
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState("");
  const name = slugify(typed);

  useEffect(() => {
    // Sent here by "Add an agent → Create new": open the form, or wait until ICM is set up, since
    // canBuild turns true when the list reloads after "Set up ICM here".
    if (openOnLoad && canBuild) setOpen(true);
  }, [openOnLoad, canBuild]);

  async function create(event: React.FormEvent) {
    event.preventDefault();
    if (!name) {
      setProblem("Give the agent a name with at least one letter or digit.");
      return;
    }
    setWorking(true);
    setProblem("");
    try {
      await createWorkspace(name, description);
      window.location.assign(workspaceChatHref(projectId, name, "new", true));
    } catch (failure) {
      let message = "The agent couldn't be created.";
      if (failure instanceof Error) message = failure.message;
      setProblem(message);
      setWorking(false);
    }
  }

  if (!open) {
    let meta = "Name it, then build it in a chat";
    if (!canBuild) meta = "Set up ICM here first";
    return <button className="chats-card chats-new ws-new" onClick={() => setOpen(true)} disabled={!canBuild}>
      <span className="chats-kind">New agent</span>
      <strong className="chats-title">Create an agent</strong>
      <span className="chats-meta">{meta}</span>
    </button>;
  }

  return <form className="ws-form" onSubmit={(event) => void create(event)} aria-label="New agent">
    <span className="chats-kind">New agent</span>
    <label>Name
      <input autoFocus value={typed} maxLength={80} onChange={(event) => setTyped(event.target.value)} placeholder="Weekly sales report" />
    </label>
    {name && <span className="ws-muted">Folder: <code>{name}</code></span>}
    <label>What it&apos;s for (optional)
      <input value={description} maxLength={MAX_DESCRIPTION} onChange={(event) => setDescription(event.target.value)} placeholder="Turns last week's orders into a short report" />
    </label>
    {problem && <span className="error" role="alert">{problem}</span>}
    <div className="ws-actions">
      <button className="ws-button" type="submit" disabled={working || !name}>Create</button>
      <button className="text-button" type="button" onClick={() => { setOpen(false); setProblem(""); }} disabled={working}>Cancel</button>
    </div>
  </form>;
}
