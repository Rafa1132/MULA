"use client";

import { useState } from "react";
import type { CliBackend } from "../types";
import { defaultBackend, MAX_TASK, taskError } from "../services/cliRuns";

type Props = {
  backends: CliBackend[];
  // A run is going, or the kill switch is on: the form can't start another.
  locked: boolean;
  onRun: (backend: string, task: string, allowWrite: boolean) => void;
};

/** What the dropdown says for one backend; one that can't run says why. */
function optionLabel(backend: CliBackend) {
  if (backend.ready) return backend.label;
  if (backend.state === "installed") return `${backend.label} (log in first)`;
  return `${backend.label} (needs setup)`;
}

/** Backend, task text and the write-access approval for one run. */
export default function CliTaskForm({ backends, locked, onRun }: Props) {
  const [backend, setBackend] = useState(() => defaultBackend(backends));
  const [task, setTask] = useState("");
  const [allowWrite, setAllowWrite] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  const problem = taskError(task);
  const chosen = backends.find((entry) => entry.name === backend);
  const nothingReady = !backends.some((entry) => entry.ready);

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    if (problem || !chosen || !chosen.ready) return;
    onRun(chosen.name, task, allowWrite);
  }

  return <form className="cli-form" onSubmit={submit} noValidate>
    <label className="cli-field">
      <span>Backend</span>
      <select value={backend} onChange={(event) => setBackend(event.target.value)} disabled={locked}>
        {nothingReady && <option value="">No CLI is ready yet</option>}
        {backends.map((entry) => <option key={entry.name} value={entry.name} disabled={!entry.ready}>{optionLabel(entry)}</option>)}
      </select>
    </label>
    <label className="cli-field">
      <span>Task</span>
      <textarea rows={5} value={task} maxLength={MAX_TASK} disabled={locked} aria-invalid={submitted && problem !== ""}
        aria-describedby="cli-task-help" placeholder="For example: summarise the files in your folder."
        onChange={(event) => setTask(event.target.value)} />
      <span id="cli-task-help" className="cli-help">
        The CLI works in its own run folder and reads the task as plain text. It can't run shell commands from it.
      </span>
      {submitted && problem && <span className="error" role="alert">{problem}</span>}
    </label>
    <label className="cli-write">
      <input type="checkbox" checked={allowWrite} disabled={locked} onChange={(event) => setAllowWrite(event.target.checked)} />
      <span>
        <strong>Approve this run to write files</strong>
        <span className="cli-help">Off by default: the run is read-only. On: only this run may create and change files in its own run folder. Owners only.</span>
      </span>
    </label>
    <button type="submit" className="account-submit" disabled={locked || nothingReady}>Run task</button>
  </form>;
}
