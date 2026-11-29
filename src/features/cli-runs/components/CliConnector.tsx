"use client";

import { useEffect, useState } from "react";
import type { CliBackend } from "../types";
import { listBackends } from "../services/cliRuns";
import "../cli-runs.css";

type Props = { name: string };

// A word, not just a colour or a tick, so the state reads without seeing the styling.
function stepWord(done: boolean) {
  if (done) return "Done";
  return "To do";
}

/**
 * The setup checklist on a CLI's Inventory card: what is done, and the exact command the owner runs
 * next. Mula only shows the command; each CLI uses its own login and Mula never signs in for the owner.
 */
export default function CliConnector({ name }: Props) {
  const [backend, setBackend] = useState<CliBackend | null>(null);
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);

  async function load(signal?: AbortSignal) {
    setError("");
    setChecking(true);
    try {
      const result = await listBackends(signal);
      setBackend(result.backends.find((entry) => entry.name === name) ?? null);
    } catch (failure) {
      if (!signal?.aborted) setError((failure as Error).message);
    } finally {
      if (!signal?.aborted) setChecking(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
    // One read per card; "Check again" repeats it.
  }, [name]);

  if (error) return <p className="error" role="alert">{error}</p>;
  if (!backend) return <p className="cli-note" role="status">Checking…</p>;
  let checkLabel = "Check again";
  if (checking) checkLabel = "Checking…";
  return <div className="cli-connector">
    <h4>Setup checklist</h4>
    <ol className="cli-checklist">
      {backend.checklist.map((step) => <li key={step.label} data-done={step.done}>
        <span className="cli-step-state">{stepWord(step.done)}</span>
        <span>{step.label}</span>
        {!step.done && step.command && <code className="cli-command">{step.command}</code>}
      </li>)}
    </ol>
    {backend.hint && !backend.ready && <p className="cli-note">{backend.hint}</p>}
    {backend.command && <p className="cli-note">Run that command in your own terminal. Mula never logs in for you.</p>}
    <button type="button" className="text-button" disabled={checking} onClick={() => { void load(); }}>{checkLabel}</button>
  </div>;
}
