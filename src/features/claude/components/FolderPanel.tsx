"use client";

import { useEffect, useState } from "react";
import { folderError, getFolder, isOwner, setFolder } from "../services/claude";
import type { FolderView } from "../types";
import "../claude.css";

/**
 * Where this project's chats work: a private folder by default, or a real folder the owner picks (like
 * running `claude` in a repo). Only the owner can change it; everyone sees it.
 */
export default function FolderPanel() {
  const [view, setView] = useState<(FolderView & { role: string }) | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    getFolder(controller.signal).then(setView).catch((failure: Error) => {
      if (!controller.signal.aborted) setError(failure.message);
    });
    return () => controller.abort();
  }, []);

  async function save(path: string | null) {
    if (path !== null) {
      const problem = folderError(path);
      if (problem) { setError(problem); return; }
    }
    setBusy(true);
    setError("");
    try {
      setView(await setFolder(path));
      setEditing(false);
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!view) {
    if (error) return <p className="error" role="alert">{error}</p>;
    return null;
  }
  let label = view.path;
  if (view.private) label = "Private folder for this project";
  return <section className="claude-folder" aria-labelledby="claude-folder-title">
    <h2 id="claude-folder-title">Working folder</h2>
    <p className="claude-folder-path"><code>{label}</code></p>
    <p className="claude-note">
      Claude Code reads and edits files here. Every edit and command still asks you first.
      {!view.private && " This is a real folder on this computer: edits you allow change your own files."}
    </p>
    {error && <p className="error" role="alert">{error}</p>}
    {isOwner(view.role) && !editing && <div className="claude-folder-actions">
      <button type="button" className="text-button" onClick={() => { setEditing(true); setDraft(view.private ? "" : view.path); setError(""); }}>Choose a folder</button>
      {!view.private && <button type="button" className="text-button" disabled={busy} onClick={() => { void save(null); }}>Use the private folder</button>}
    </div>}
    {isOwner(view.role) && editing && <form className="claude-folder-form" onSubmit={(event) => { event.preventDefault(); void save(draft); }}>
      <label>
        <span>Full path of the folder</span>
        <input value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="/Users/you/my-project" maxLength={1024} autoFocus />
      </label>
      <button type="submit" className="account-submit" disabled={busy}>Use this folder</button>
      <button type="button" className="text-button" onClick={() => { setEditing(false); setError(""); }}>Cancel</button>
    </form>}
    {!isOwner(view.role) && <p className="claude-note">Only the project owner can change the folder.</p>}
  </section>;
}
