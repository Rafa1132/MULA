"use client";

import { useState } from "react";
import { BuilderError, editAgentFile } from "../services/api";
import type { AgentFile, Finding } from "../services/api";

type Props = {
  agent: string;
  file: AgentFile;
  // Why editing is off right now (unsaved stage changes would be lost), or "" when it can be edited.
  lockedReason: string;
  onSaved: (version: number) => void;
};

/**
 * One file in the editor area: read it, or edit and save it as the agent's next version. A file that
 * isn't saved yet (`preview`) is shown as Mula would write it, read only.
 */
export default function FileView({ agent, file, lockedReason, onSaved }: Props) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(file.text ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [findings, setFindings] = useState<Finding[]>([]);

  async function save() {
    setBusy(true);
    setError("");
    setFindings([]);
    try {
      const saved = await editAgentFile(agent, file.path, text);
      setEditing(false);
      onSaved(saved.version);
    } catch (failure) {
      let message = "The file couldn't be saved. Please try again.";
      if (failure instanceof Error) message = failure.message;
      if (failure instanceof BuilderError) setFindings(failure.findings.filter((finding) => finding.level === "error"));
      setError(message);
    } finally {
      setBusy(false);
    }
  }

  function cancel() {
    setText(file.text ?? "");
    setEditing(false);
    setError("");
    setFindings([]);
  }

  const editable = file.text !== null && !file.preview;
  return <section className="file-view" aria-label={file.path}>
    <header className="file-view-head">
      <p className="file-view-path">{agent || "new-agent"}/{file.path}</p>
      {!editing && editable && <button type="button" className="account-toggle" onClick={() => setEditing(true)} disabled={Boolean(lockedReason)}>Edit</button>}
    </header>
    {lockedReason && !editing && editable && <p className="builder-muted">{lockedReason}</p>}
    {file.preview && file.text !== null && <p className="builder-muted">Not saved yet: this is the file Mula will write when you save.</p>}
    {file.preview && file.text === null && <p className="builder-muted">Not written yet. Fill in the agent&apos;s name, description and stages to preview this file.</p>}
    {!file.preview && file.text === null && <p className="builder-muted">This isn&apos;t a text file, so it can&apos;t be shown here ({file.bytes} bytes).</p>}
    {file.text !== null && !editing && <pre className="file-view-text">{file.text}</pre>}
    {editing && <>
      <textarea className="builder-textarea file-view-editor" value={text} onChange={(event) => setText(event.target.value)}
        aria-label={`Contents of ${file.path}`} spellCheck={false} autoFocus />
      {error && <div className="builder-problems" role="alert">
        <p>{error}</p>
        {findings.length > 0 && <ul>{findings.map((finding, index) => <li key={index}><code>{finding.path || agent}</code> {finding.message}</li>)}</ul>}
      </div>}
      <div className="builder-actions">
        <button type="button" className="account-submit" onClick={() => void save()} disabled={busy || text === file.text}>Save file</button>
        <button type="button" className="account-toggle" onClick={cancel} disabled={busy}>Cancel</button>
        <span className="builder-muted">Mula checks the agent before saving; the change becomes a new version.</span>
      </div>
    </>}
  </section>;
}
