"use client";

import { useEffect, useState } from "react";
import { connectThisComputer, readLocalConnect, readProjectConnect } from "../services/connect";
import "../connect.css";

/** A "Connect this computer" button: the local web app makes or reuses a key and starts Mula Connect. */
export default function ConnectThisComputer({ onConnected }: { onConnected?: () => void }) {
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState("");

  async function connect() {
    setWorking(true);
    setProblem("");
    try {
      const result = await connectThisComputer();
      if (result.online) {
        onConnected?.();
      } else {
        setProblem(result.detail || "Mula Connect started but hasn't reached Mula yet. Try again in a moment.");
      }
    } catch (failure) {
      let message = "Couldn't connect this computer.";
      if (failure instanceof Error) message = failure.message;
      setProblem(message);
    } finally {
      setWorking(false);
    }
  }

  let label = "Connect this computer";
  if (working) label = "Connecting…";
  return <span className="connect-this">
    <button type="button" className="account-toggle" disabled={working} onClick={() => void connect()}>{label}</button>
    {problem && <small role="alert">{problem}</small>}
  </span>;
}

/**
 * Opening a chat in a project that runs Claude on each person's computer connects this one by itself,
 * when this copy of Mula is local and the helper isn't already online. A failure stays quiet here: the
 * send then says "Open Mula Connect…" with the button above, which shows the reason.
 */
export function useAutoConnect(projectId: string | null, enabled: boolean) {
  useEffect(() => {
    if (!enabled || !projectId) return;
    async function connectIfNeeded(id: string) {
      const local = await readLocalConnect();
      if (!local.available || local.online) return;
      const project = await readProjectConnect(id);
      if (!project.enabled) return;
      await connectThisComputer();
    }
    connectIfNeeded(projectId).catch(() => {
      // Reported on send instead (see above).
    });
  }, [projectId, enabled]);
}
