"use client";

import { useEffect, useRef, useState } from "react";
import { Icon } from "@/common/components";
import { addedAgentFrom } from "@/features/landing/services/catalogue-add";
import { agentHref } from "@/features/agent-builder/services/links";
import { displayName } from "@/features/workspaces/services/workspaces";
import { SavedAgent, fetchAgents } from "../services/projects";
import AddAgentDialog from "./AddAgentDialog";

/**
 * The Workspace page's Agents: the ICM workspaces saved in this account's inventory, which belong to
 * the whole workspace and can be added to any project (from a project's Inventory page). It loads on
 * its own, so a failure here never hides the projects above it.
 *
 * "Add an agent" opens a window with the two ways in: create a new one in the agent builder or pull one
 * from the Catalogue. Both link back here with ?added=<name>. See AddAgentDialog.
 */
export default function AgentsSection() {
  const [agents, setAgents] = useState<SavedAgent[]>([]);
  const [adding, setAdding] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  // The agent just added (the Catalogue and the agent builder link back here with ?added=<name>), named and highlighted once.
  const [justAdded, setJustAdded] = useState("");
  const section = useRef<HTMLElement>(null);

  async function load() {
    setLoading(true);
    setError("");
    try {
      setAgents(await fetchAgents());
    } catch (failure) {
      let message = "Could not load your agents.";
      if (failure instanceof Error) message = failure.message;
      setError(message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
    const added = addedAgentFrom(window.location.search);
    if (added) {
      setJustAdded(added);
      // Drop ?added from the address, so a reload doesn't announce it again; #agents stays.
      window.history.replaceState(null, "", `${window.location.pathname}#agents`);
    }
  }, []);

  useEffect(() => {
    // The page opens on the full-height orb, and the list loads after it, so the browser's own jump to
    // #agents lands too early. Bring the section into view once the new agent is there to see.
    if (justAdded && !loading) section.current?.scrollIntoView({ block: "start" });
  }, [justAdded, loading]);

  return <section ref={section} id="agents" className="workspace-agents" aria-labelledby="workspace-agents-title">
    <div className="workspace-section-head">
      <div className="workspace-intro">
        <p className="workspace-eyebrow">Agents</p>
        <h2 id="workspace-agents-title" className="workspace-title">Your agents</h2>
        <p>Saved to your account and ready for any project. Create a new agent, or pull one from the Catalogue.</p>
      </div>
      <div className="workspace-section-actions">
        <button type="button" className="account-submit" onClick={() => setAdding(true)}>Add an agent</button>
      </div>
    </div>
    {adding && <AddAgentDialog onClosed={() => setAdding(false)} />}
    {justAdded && !loading && !error && <p className="workspace-agent-added" role="status">{displayName(justAdded)} was added to your agents. Open a project&apos;s Agents page and choose Add from inventory to use it there.</p>}
    {loading && <p role="status">Loading your agents…</p>}
    {!loading && error && <div className="workspace-empty">
      <p role="alert">{error}</p>
      <button type="button" className="account-toggle" onClick={() => void load()}>Try again</button>
    </div>}
    {!loading && !error && agents.length === 0 && <p className="workspace-empty">No agents yet. Choose Add an agent to create one or pull one from the Catalogue.</p>}
    {!loading && !error && agents.length > 0 && <ul className="project-grid" aria-label="Saved agents">
      {agents.map((agent) => <li key={agent.name} className={cardClass(agent.name === justAdded)}>
        <span className="project-card-icon" aria-hidden="true"><Icon name="agent" /></span>
        <h3><a href={agentHref(agent.name)}>{displayName(agent.name)}</a></h3>
        {agent.description && <p className="project-card-description">{agent.description}</p>}
        <p className="project-card-meta">V{agent.version}{agent.status === "draft" && " · Draft"} · Saved {new Date(agent.updated_at).toLocaleDateString()}</p>
      </li>)}
    </ul>}
  </section>;
}

/** A saved agent's card, which opens its dashboard; the one just added is outlined. */
function cardClass(isNew: boolean) {
  if (isNew) return "project-card agent-card project-card-new";
  return "project-card agent-card";
}
