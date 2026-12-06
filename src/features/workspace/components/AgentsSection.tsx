"use client";

import { useEffect, useRef, useState } from "react";
import { Icon } from "@/common/components";
import { CATALOGUE_ENTRIES, CatalogueImage } from "@/features/catalogue";
// The cards reuse the Catalogue's card styles (all prefixed catalogue-), so an agent looks the same in both places.
import "@/features/catalogue/catalogue.css";
import { addedAgentFrom } from "@/features/landing/services/catalogue-add";
import { agentHref } from "@/features/agent-builder/services/links";
import { displayName } from "@/features/workspaces/services/workspaces";
import { SavedAgent, fetchAgents } from "../services/projects";
import { artworkFor } from "../services/agent-art";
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
    {!loading && !error && agents.length > 0 && <ul className="catalogue-grid catalogue-grid-agent" aria-label="Saved agents">
      {agents.map((agent) => <AgentCard key={agent.name} agent={agent} isNew={agent.name === justAdded} />)}
    </ul>}
  </section>;
}

/**
 * A saved agent's card, in the Catalogue card's design: the picture first, then the name, the version and
 * the description cut to two lines. The name's link covers the whole card and opens the agent; Open does
 * the same for those who look for a button. The one just added is outlined.
 */
function AgentCard({ agent, isNew }: { agent: SavedAgent; isNew: boolean }) {
  const name = displayName(agent.name);
  const headingId = `agent-card-${agent.name}`;
  const art = artworkFor(agent.name, CATALOGUE_ENTRIES);
  let cardClass = "catalogue-card catalogue-card-agent agent-card";
  if (isNew) cardClass += " agent-card-new";
  return <li className={cardClass}>
    <article aria-labelledby={headingId}>
      <div className="catalogue-media">
        <CatalogueImage src={art.src} alt={art.alt} name={name} type="agent" />
        {agent.status === "draft" && <span className="catalogue-status" data-status="draft">Draft</span>}
      </div>
      <div className="catalogue-caption">
        <div className="catalogue-text">
          <div className="catalogue-title">
            <h3 id={headingId}><a className="catalogue-card-link" href={agentHref(agent.name)}>{name}</a></h3>
            <span className="catalogue-type catalogue-type-agent"><Icon name="agent" />Agent</span>
          </div>
          <p className="catalogue-publisher">V{agent.version} · Saved {new Date(agent.updated_at).toLocaleDateString()}</p>
          {agent.description && <p className="catalogue-description" title={agent.description}>{agent.description}</p>}
        </div>
        <a className="catalogue-action" href={agentHref(agent.name)} aria-label={`Open ${name}`}>Open</a>
      </div>
    </article>
  </li>;
}
