"use client";

import { useRef, useState } from "react";
import { isOwner } from "@/features/claude";
import { formatChatDate } from "@/features/chats/services/chats";
import type { InventoryWorkspace, Issue } from "../types";
import { WorkspaceError, addFromInventory, displayName, downloadWorkspace, listInventory, uploadWorkspace } from "../services/workspaces";
import { IssueList } from "./StageStrip";
import { Shell, usePageData } from "./shell";

/** Inventory in Claude Code mode: the workspaces saved in your Mula account, ready to add to any project. */
export default function WorkspaceInventoryPage() {
  const [saved, setSaved] = useState<InventoryWorkspace[]>([]);
  const [role, setRole] = useState("");
  const [issues, setIssues] = useState<Issue[]>([]);
  const [working, setWorking] = useState(false);
  const [notice, setNotice] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const state = usePageData(async (signal) => {
    const result = await listInventory(signal);
    setSaved(result.workspaces);
    setRole(result.role);
  });

  async function act(work: () => Promise<string>) {
    setWorking(true);
    state.setError("");
    setIssues([]);
    setNotice("");
    try {
      setNotice(await work());
      setSaved((await listInventory()).workspaces);
    } catch (failure) {
      let message = "That didn't work. Please try again.";
      if (failure instanceof Error) message = failure.message;
      state.setError(message);
      if (failure instanceof WorkspaceError) setIssues(failure.issues);
    } finally {
      setWorking(false);
    }
  }

  function upload(file: File | undefined) {
    if (!file) return;
    void act(async () => {
      const added = await uploadWorkspace(file, false);
      return `${displayName(added.name)} was saved as V${added.version}.`;
    });
  }

  // Uploading and adding are the project owner's calls (the server checks too); downloading is anyone's.
  const owner = isOwner(role);

  return <Shell state={state} loadingText="Opening your inventory…" section="/inventory">
    <div className="chats-intro">
      <h1>Inventory</h1>
      <p>Workspaces saved in your Mula account. Add one to this project, or download it as a .zip.</p>
    </div>
    {owner && <div className="ws-actions">
      <button className="ws-button ws-button-quiet" onClick={() => fileInput.current?.click()} disabled={working}>Upload .zip</button>
      <input ref={fileInput} type="file" accept=".zip,application/zip" hidden onChange={(event) => { upload(event.target.files?.[0]); event.target.value = ""; }} />
    </div>}
    {state.error && <p className="error" role="alert">{state.error}</p>}
    <IssueList issues={issues} />
    {notice && <p className="ws-notice" role="status">{notice}</p>}
    {saved.length === 0 && <p className="chats-empty">Nothing saved yet. Open a Ready workspace and choose Save to my inventory.</p>}
    <ul className="chats-grid" aria-label="Saved workspaces">
      {saved.map((item) => <li key={item.name}>
        <div className="chats-card">
          <span className="chats-kind">Workspace · V{item.version}</span>
          <strong className="chats-title">{displayName(item.name)}</strong>
          <span className="ws-description">{item.description}</span>
          <span className="chats-meta">Saved {formatChatDate(item.updated_at)}</span>
          <div className="ws-actions">
            {owner && <button className="ws-button ws-button-quiet" disabled={working} onClick={() => void act(async () => {
              await addFromInventory(item.name);
              return `${displayName(item.name)} was added to this project.`;
            })}>Add to this project</button>}
            <button className="ws-button ws-button-quiet" disabled={working} onClick={() => void act(async () => { await downloadWorkspace(item.name, "inventory"); return ""; })}>Download .zip</button>
          </div>
        </div>
      </li>)}
    </ul>
  </Shell>;
}
