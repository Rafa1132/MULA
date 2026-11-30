"use client";

import { useState } from "react";
import { Shell, usePageData } from "@/features/workspaces";
import type { Teammate } from "../services/teammates";
import { ROLE_LABELS, listTeammates } from "../services/teammates";
import TeammatesPanel from "./TeammatesPanel";
import "../workspace.css";

/**
 * The project's Team page (/projects/<id>/team): who is on this project. The owner gets the same
 * teammates panel as the project card (add by username, roles, remove); everyone else sees the list.
 * The server checks every change itself (server: workspaces/members.py).
 */
export default function TeamMembersPage() {
  const [teammates, setTeammates] = useState<Teammate[]>([]);
  const [projectName, setProjectName] = useState("this project");
  const state = usePageData(async (signal) => {
    setTeammates(await listTeammates(state.projectId));
    const response = await fetch("/api/projects", { cache: "no-store", signal });
    if (!response.ok) return;
    // /api/projects is a list of { id, display_name }; anything else just leaves the generic name.
    const projects: unknown = await response.json();
    if (!Array.isArray(projects)) return;
    const current = projects.find((project) => project?.id === state.projectId);
    if (current && typeof current.display_name === "string") setProjectName(current.display_name);
  });
  const owner = teammates.some((person) => person.you && person.role === "owner");

  let body;
  let note = " Only the owner can add or remove people.";
  if (owner) {
    note = "";
    body = <TeammatesPanel projectId={state.projectId} projectName={projectName} />;
  } else {
    body = <ul className="teammates-list">
      {teammates.map((person) => <li key={person.account_id}>
        <span className="avatar" aria-hidden="true">{person.username.slice(0, 1).toUpperCase()}</span>
        <strong>{person.username}</strong>
        {person.you && <span className="teammates-you">(you)</span>}
        <span className="teammates-role">{ROLE_LABELS[person.role]}</span>
      </li>)}
    </ul>;
  }
  return <Shell state={state} loadingText="Opening your team…" section="/team">
    <div className="team-members">
      <h1>Team</h1>
      <p>Everyone on {projectName}.{note}</p>
      {state.error && <p className="error" role="alert">{state.error}</p>}
      {body}
    </div>
  </Shell>;
}
