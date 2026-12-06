"use client";

import { useEffect, useRef, useState } from "react";
import { projectPath } from "@/common/services/project";
import { fetchProjects } from "@/features/workspace/services/projects";
import type { Project } from "@/features/workspace/services/projects";
import { addToProject } from "../services/api";

type Props = { agent: string; title: string };

type Load = "loading" | "ready" | "error";

/**
 * "Add to project" on a saved agent's page: a window listing the account's projects; choosing one copies
 * the saved agent into it, where it shows on that project's Agents page.
 */
export default function AddToProject({ agent, title }: Props) {
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" className="account-submit agent-head-add" onClick={() => setOpen(true)}>Add to project</button>
    {open && <ProjectPicker agent={agent} title={title} onClosed={() => setOpen(false)} />}
  </>;
}

function ProjectPicker({ agent, title, onClosed }: Props & { onClosed: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [load, setLoad] = useState<Load>("loading");
  const [projects, setProjects] = useState<Project[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [added, setAdded] = useState<Project | null>(null);

  useEffect(() => {
    // A modal dialog traps focus, gives Escape and a backdrop, and returns focus to the opener on close.
    dialog.current?.showModal();
    fetchProjects().then((list) => {
      setProjects(list);
      setLoad("ready");
    }).catch((failure) => {
      let message = "Your projects couldn't be loaded.";
      if (failure instanceof Error) message = failure.message;
      setError(message);
      setLoad("error");
    });
  }, []);

  async function add(project: Project) {
    setBusy(project.id);
    setError("");
    try {
      await addToProject(agent, project.id);
      setAdded(project);
    } catch (failure) {
      let message = "The agent couldn't be added. Please try again.";
      if (failure instanceof Error) message = failure.message;
      setError(message);
    } finally {
      setBusy("");
    }
  }

  return <dialog ref={dialog} className="agent-dialog" aria-labelledby="add-to-project-title" onClose={onClosed}
    onClick={(event) => { if (event.target === dialog.current) dialog.current?.close(); }}>
    <header className="agent-dialog-head">
      <h2 id="add-to-project-title">Add {title} to a project</h2>
      <button type="button" className="icon-button" aria-label="Close" onClick={() => dialog.current?.close()}><span aria-hidden="true">×</span></button>
    </header>
    {load === "loading" && <p className="muted" role="status">Loading your projects…</p>}
    {error && <p className="notice notice-strong" role="alert">{error}</p>}
    {added && <p className="notice" role="status">
      Added to {added.display_name}. <a href={projectPath(added.id, "/agents")}>Open its Agents page</a>
    </p>}
    {load === "ready" && projects.length === 0 && <p className="muted">
      You have no projects yet. <a href="/workspace">Create one on your workspace</a>, then add the agent to it.
    </p>}
    {load === "ready" && projects.length > 0 && !added && <ul className="project-picker" aria-label="Your projects">
      {projects.map((project) => <li key={project.id}>
        <button type="button" className="project-picker-item" disabled={busy !== ""} onClick={() => void add(project)}>
          <span>{project.display_name}</span>
          {busy === project.id && <span className="muted">Adding…</span>}
        </button>
      </li>)}
    </ul>}
  </dialog>;
}
