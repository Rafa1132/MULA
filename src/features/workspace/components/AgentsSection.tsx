"use client";

import { useEffect, useState } from "react";
import { Icon } from "@/common/components";
import { displayName } from "@/features/workspaces/services/workspaces";
import { SavedAgent, fetchAgents } from "../services/projects";

/**
 * The Workspace page's Agents: the ICM workspaces saved in this account's inventory, which belong to
 * the whole workspace and can be added to any project (from a project's Inventory page). It loads on
 * its own, so a failure here never hides the projects above it.
 */
export default function AgentsSection() {
  const [agents, setAgents] = useState<SavedAgent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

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
  }, []);

  return <section className="workspace-agents" aria-labelledby="workspace-agents-title">
    <div className="workspace-section-head">
      <div className="workspace-intro">
        <p className="workspace-eyebrow">Agents</p>
        <h2 id="workspace-agents-title" className="workspace-title">Your agents</h2>
        <p>Saved to your account and ready for any project. Build one in a project&apos;s Agents page, then choose Save to my inventory.</p>
      </div>
    </div>
    {loading && <p role="status">Loading your agents…</p>}
    {!loading && error && <div className="workspace-empty">
      <p role="alert">{error}</p>
      <button type="button" className="account-toggle" onClick={() => void load()}>Try again</button>
    </div>}
    {!loading && !error && agents.length === 0 && <p className="workspace-empty">No agents saved yet. Open a project, build an agent in Agents, and save it to your inventory to see it here.</p>}
    {!loading && !error && agents.length > 0 && <ul className="project-grid" aria-label="Saved agents">
      {agents.map((agent) => <li key={agent.name} className="project-card">
        <span className="project-card-icon" aria-hidden="true"><Icon name="agent" /></span>
        <h3>{displayName(agent.name)}</h3>
        {agent.description && <p className="project-card-description">{agent.description}</p>}
        <p className="project-card-meta">V{agent.version} · Saved {new Date(agent.updated_at).toLocaleDateString()}</p>
      </li>)}
    </ul>}
  </section>;
}
