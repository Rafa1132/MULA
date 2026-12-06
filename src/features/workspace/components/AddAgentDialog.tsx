"use client";

import { useEffect, useRef } from "react";
import { Icon } from "@/common/components";
import { NEW_AGENT_HREF } from "@/features/agent-builder/services/links";

// The Catalogue's public shop page, where ready-made agents are listed.
const CATALOGUE_HREF = "/mula-catalogue";

type Props = { onClosed: () => void };

/**
 * The "Add an agent" window: create a new agent, or pull one from the Catalogue. Both put the agent in
 * the account's own agents, so neither needs a project; it is added to projects later.
 */
export default function AddAgentDialog({ onClosed }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    // A modal dialog traps focus, gives Escape and a backdrop, and returns focus to the opener on close.
    dialog.current?.showModal();
  }, []);

  function close() {
    dialog.current?.close();
  }

  return <dialog ref={dialog} className="add-agent-dialog" aria-labelledby="add-agent-title" onClose={onClosed}
    onClick={(event) => { if (event.target === dialog.current) close(); }}>
    <header className="add-agent-head">
      <h2 id="add-agent-title">Add an agent</h2>
      <button type="button" className="icon-button" aria-label="Close" onClick={close}><span aria-hidden="true">×</span></button>
    </header>
    <ul className="add-agent-options" aria-label="Ways to add an agent">
      <li>
        <a className="add-agent-option" href={NEW_AGENT_HREF} autoFocus>
          <span className="add-agent-option-icon" aria-hidden="true"><Icon name="agent" /></span>
          <strong>Create new</strong>
          <span className="add-agent-option-meta">Write it layer by layer, then arrange its stages as cards.</span>
        </a>
      </li>
      <li>
        <a className="add-agent-option" href={CATALOGUE_HREF}>
          <span className="add-agent-option-icon" aria-hidden="true"><Icon name="agent" /></span>
          <strong>Pull from Catalogue</strong>
          <span className="add-agent-option-meta">Start from a ready-made agent in the Mula Catalogue.</span>
        </a>
      </li>
    </ul>
  </dialog>;
}
