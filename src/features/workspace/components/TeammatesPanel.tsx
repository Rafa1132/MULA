"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ConnectSwitch } from "@/features/connect";
import type { TeamRole, Teammate } from "../services/teammates";
import { ROLE_HINTS, ROLE_LABELS, addTeammate, allowOpenRouter, changeRole, cleanUsername, listTeammates, removeTeammate } from "../services/teammates";

// onClose is left out on the Team page, where the panel is the page itself and has nothing to close.
type Props = { projectId: string; projectName: string; onClose?: () => void };

/** For the owner, inside a project card or on the Team page: who is on the project, adding someone by username, roles. */
export default function TeammatesPanel({ projectId, projectName, onClose }: Props) {
  const [teammates, setTeammates] = useState<Teammate[] | null>(null);
  const [username, setUsername] = useState("");
  const [role, setRole] = useState<TeamRole>("editor");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const headingId = `teammates-${projectId}`;

  useEffect(() => {
    listTeammates(projectId).then(setTeammates).catch((failure: Error) => setError(failure.message));
  }, [projectId]);

  async function act(work: () => Promise<string>) {
    setWorking(true);
    setError("");
    setNotice("");
    try {
      setNotice(await work());
      setTeammates(await listTeammates(projectId));
    } catch (failure) {
      let message = "That didn't work. Please try again.";
      if (failure instanceof Error) message = failure.message;
      setError(message);
    } finally {
      setWorking(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const name = cleanUsername(username);
    if (!name) {
      setError("Type your teammate's Mula username (3–40 letters, numbers, _ . or -).");
      return;
    }
    void act(async () => {
      const added = await addTeammate(projectId, name, role);
      setUsername("");
      return `${added.username} was added as ${ROLE_LABELS[added.role].toLowerCase()}.`;
    });
  }

  return <section className="teammates" aria-labelledby={headingId}
    onKeyDown={(event) => { if (event.key === "Escape" && onClose) { event.preventDefault(); onClose(); } }}>
    <h4 id={headingId}>Teammates on {projectName}</h4>
    {teammates === null && !error && <p className="teammates-loading" role="status">Loading…</p>}
    {teammates !== null && <ul className="teammates-list">
      {teammates.map((person) => <li key={person.account_id}>
        <span className="avatar" aria-hidden="true">{person.username.slice(0, 1).toUpperCase()}</span>
        <strong>{person.username}</strong>
        {person.you && <span className="teammates-you">(you)</span>}
        {person.role === "owner" && <span className="teammates-role">Owner</span>}
        {person.role !== "owner" && <>
          <label className="sr-only" htmlFor={`role-${person.account_id}`}>Role for {person.username}</label>
          <select id={`role-${person.account_id}`} value={person.role} disabled={working}
            onChange={(event) => {
              const next = event.target.value as TeamRole;
              void act(async () => { await changeRole(projectId, person.account_id, next); return `${person.username} is now ${ROLE_LABELS[next].toLowerCase()}.`; });
            }}>
            <option value="editor">Editor</option>
            <option value="member">Member</option>
          </select>
          <label className="teammates-openrouter" title="Lets them pick OpenRouter as their coding agent, paid from your OpenRouter credit">
            <input type="checkbox" checked={person.openrouter_allowed} disabled={working}
              onChange={(event) => {
                const allowed = event.target.checked;
                void act(async () => {
                  await allowOpenRouter(projectId, person.account_id, allowed);
                  if (allowed) return `${person.username} can now use your OpenRouter credit.`;
                  return `${person.username} can no longer use your OpenRouter credit.`;
                });
              }} />
            OpenRouter (your credit)
          </label>
          <button type="button" className="text-button" disabled={working} aria-label={`Remove ${person.username}`}
            onClick={() => void act(async () => { await removeTeammate(projectId, person.account_id); return `${person.username} was removed.`; })}>
            Remove
          </button>
        </>}
      </li>)}
    </ul>}
    <form className="teammates-add" onSubmit={submit}>
      <label htmlFor={`add-${projectId}`}>Add by username</label>
      <div className="teammates-add-row">
        <input id={`add-${projectId}`} value={username} maxLength={40} autoComplete="off" spellCheck={false}
          onChange={(event) => setUsername(event.target.value)} placeholder="sari" disabled={working} />
        <label className="sr-only" htmlFor={`add-role-${projectId}`}>Role</label>
        <select id={`add-role-${projectId}`} value={role} onChange={(event) => setRole(event.target.value as TeamRole)} disabled={working}>
          <option value="editor">Editor</option>
          <option value="member">Member</option>
        </select>
        <button type="submit" className="account-submit" disabled={working || !username.trim()}>Add</button>
      </div>
      <small>{ROLE_HINTS[role]}. They need a Mula account first.</small>
    </form>
    <ConnectSwitch projectId={projectId} />
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="teammates-notice" role="status">{notice}</p>}
    {onClose && <div className="project-card-actions">
      <button type="button" className="account-toggle" onClick={onClose}>Done</button>
    </div>}
  </section>;
}
