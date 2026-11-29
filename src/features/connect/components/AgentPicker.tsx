"use client";

import { useEffect, useState } from "react";
import { agentHint, agentLabel, chooseCodingAgent, readCodingAgent } from "../services/connect";
import type { AgentId, CodingAgent } from "../services/connect";
import "../connect.css";

type Props = {
  projectId: string;
  // Opens the choices from outside, e.g. after a send was refused for want of an agent.
  forceOpen?: boolean;
  onChange?: (view: CodingAgent) => void;
  disabled?: boolean;
};

/**
 * Which coding agent answers your messages in a Mula Connect project: Claude, ChatGPT, Local or
 * OpenRouter (server: features/connect/agents.py). The choices show until one is picked; after that
 * a one-line "Coding agent: Claude · Change" opens them again.
 */
export default function AgentPicker({ projectId, forceOpen = false, onChange, disabled = false }: Props) {
  const [view, setView] = useState<CodingAgent | null>(null);
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    readCodingAgent(projectId).then((loaded) => {
      setView(loaded);
      onChange?.(loaded);
    }).catch((failure: Error) => setProblem(failure.message));
  }, [projectId]);

  useEffect(() => {
    if (forceOpen) setOpen(true);
  }, [forceOpen]);

  async function choose(agent: AgentId) {
    setSaving(true);
    setProblem("");
    try {
      const saved = await chooseCodingAgent(projectId, agent);
      setView(saved);
      setOpen(false);
      onChange?.(saved);
    } catch (failure) {
      let message = "Couldn't save your coding agent.";
      if (failure instanceof Error) message = failure.message;
      setProblem(message);
    } finally {
      setSaving(false);
    }
  }

  if (view === null) {
    if (problem) return <p className="error" role="alert">{problem}</p>;
    return null;
  }
  const showChoices = open || view.agent === null;
  if (!showChoices) {
    const hint = agentHint(view);
    return <div className="agent-current">
      <span>Coding agent: <strong>{agentLabel(view)}</strong></span>
      <button type="button" className="text-button" disabled={disabled} onClick={() => setOpen(true)}>Change</button>
      {hint && <small className="agent-hint">{hint}</small>}
    </div>;
  }
  return <section className="agent-picker" aria-labelledby="agent-picker-title">
    <h3 id="agent-picker-title">Which coding agent do you want to use?</h3>
    <p>It answers your messages in projects that run on each person's computer. You can change it any time.</p>
    <ul>
      {view.choices.map((choice) => <li key={choice.id}>
        <button type="button" className="agent-choice" aria-pressed={view.agent === choice.id}
          disabled={disabled || saving || !choice.available} onClick={() => void choose(choice.id)}>
          <strong>{choice.label}</strong>
          <span>{choice.detail}</span>
          {!choice.available && choice.reason && <small>{choice.reason}</small>}
        </button>
      </li>)}
    </ul>
    {view.agent !== null && <button type="button" className="text-button" onClick={() => setOpen(false)}>Keep {agentLabel(view)}</button>}
    {problem && <p className="error" role="alert">{problem}</p>}
  </section>;
}
