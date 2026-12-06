"use client";

import { useState } from "react";
import { useViewer } from "../services/account";
import type { Viewer } from "../services/account";
import { addCatalogueAgent, myAgentsHref } from "../services/catalogue-add";
import { accountHref } from "../services/return-path";

type Props = {
  comingSoon: boolean;
  /** The ICM agent Mula ships for this entry; without one there is nothing to add yet. */
  agentTemplate?: string;
  /** This product page's own path, so logging in or registering comes back here to add the agent. */
  pagePath: string;
  viewer?: Viewer;
};

/**
 * The product page's main button. Visitors are asked to log in first. Someone signed in adds the
 * agent to their own inventory with one click, then lands on My agents, where it now shows.
 */
export default function ProductAction({ comingSoon, agentTemplate, pagePath, viewer: initialViewer }: Props) {
  const viewer = useViewer(initialViewer);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");

  if (comingSoon || !agentTemplate) {
    return <button type="button" className="product-action" disabled>Coming soon</button>;
  }
  if (viewer.state === "checking") return <div className="product-action-placeholder" aria-hidden="true" />;
  if (viewer.state === "signed-out") {
    return <div className="product-action-group">
      <a className="product-action" href={accountHref("login", pagePath)}>Log in to add</a>
      <a className="product-action-secondary" href={accountHref("register", pagePath)}>New to Mula? Create an account</a>
    </div>;
  }

  const template = agentTemplate;
  async function add() {
    setAdding(true);
    setError("");
    try {
      const added = await addCatalogueAgent(template);
      // Back to My agents, which names the agent that was just added.
      window.location.assign(myAgentsHref(added.name));
    } catch (failure) {
      let message = "The agent couldn't be added. Please try again.";
      if (failure instanceof Error) message = failure.message;
      setError(message);
      setAdding(false);
    }
  }

  let label = "Add agent";
  if (adding) label = "Adding…";
  return <div className="product-action-group">
    <button type="button" className="product-action" onClick={() => void add()} disabled={adding}>{label}</button>
    <p className="product-action-note">It goes to My agents, ready to add to any project.</p>
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}
