"use client";

import { useEffect, useState } from "react";
import type { ProjectConnect } from "../services/connect";
import "../connect.css";
import { readProjectConnect, switchProjectConnect } from "../services/connect";

/** In a project's Teammates panel (owner): run Claude on each sender's own computer, or on the server. */
export default function ConnectSwitch({ projectId }: { projectId: string }) {
  const [state, setState] = useState<ProjectConnect | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const inputId = `connect-${projectId}`;

  useEffect(() => {
    readProjectConnect(projectId).then(setState).catch((failure: Error) => setError(failure.message));
  }, [projectId]);

  async function toggle(enabled: boolean) {
    setWorking(true);
    setError("");
    try {
      setState(await switchProjectConnect(projectId, enabled));
    } catch (failure) {
      let message = "That didn't work. Please try again.";
      if (failure instanceof Error) message = failure.message;
      setError(message);
    } finally {
      setWorking(false);
    }
  }

  return <div className="connect-switch">
    <label htmlFor={inputId}>
      <input id={inputId} type="checkbox" checked={state?.enabled ?? false} disabled={working || state === null}
        onChange={(event) => void toggle(event.target.checked)} />
      Run Claude on each person&apos;s own computer
    </label>
    <small>
      Each message runs on its sender&apos;s computer with their own Claude, through Mula Connect (Settings → Connect a computer).
      The files stay here and sync both ways.
      {state?.enabled && !state.online && " Your computer isn't connected yet, so you can't send until it is."}
    </small>
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}
