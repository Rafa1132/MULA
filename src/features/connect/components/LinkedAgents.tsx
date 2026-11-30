"use client";

import { useEffect, useState } from "react";
import { connectAgentHere, linkStatus, makeSetupCode, readLinkedAgents, readLocalConnect, setupSummary, unlinkAgent } from "../services/connect";
import type { LinkedAgent, LinkedAgents as Links, SetupCode } from "../services/connect";
import "../connect.css";

const POLL_MS = 5_000;

/**
 * Settings → Coding agents: connect your own Claude and ChatGPT logins to your Mula account (server:
 * connect/linking.py) with one button. Connect links the login on your computer and adds Mula's tools
 * (MCP) to Claude Code or Codex there:
 * - on the local web app, the page does it right away (server/local-helper.ts);
 * - on the hosted site, which can't reach your computer, it shows one line to paste in Terminal, with a
 *   one-time code (server: connect/setup_codes.py), and watches until the agent turns up linked.
 * Remove stops the agent's chats and tools at once.
 */
export default function LinkedAgents() {
  const [links, setLinks] = useState<Links | null>(null);
  const [local, setLocal] = useState(false);
  const [working, setWorking] = useState("");
  const [problem, setProblem] = useState("");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [pending, setPending] = useState<{ agent: LinkedAgent["id"]; setup: SetupCode; until: number } | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    readLinkedAgents().then(setLinks).catch((failure: Error) => setProblem(failure.message));
    // A hosted copy answers 403 or "unavailable"; either way the page falls back to the command.
    readLocalConnect().then((status) => setLocal(status.available)).catch(() => setLocal(false));
  }, []);

  // While a pasted command runs on the person's computer, check every few seconds until it's linked.
  useEffect(() => {
    if (pending === null) return;
    const timer = setInterval(() => {
      if (Date.now() > pending.until) {
        setPending(null);
        setProblem("That command expired. Press Connect for a new one.");
        return;
      }
      readLinkedAgents().then((fresh) => {
        setLinks(fresh);
        if (fresh.agents.some((agent) => agent.id === pending.agent && agent.linked)) setPending(null);
      }).catch(() => {
        // A missed check is retried on the next tick.
      });
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [pending]);

  function failed(failure: unknown, fallback: string) {
    let message = fallback;
    if (failure instanceof Error) message = failure.message;
    setProblem(message);
  }

  async function connect(agent: LinkedAgent) {
    setWorking(agent.id);
    setProblem("");
    setCopied(false);
    try {
      if (local) {
        const result = await connectAgentHere(agent.id);
        setNotes({ ...notes, [agent.id]: setupSummary(result, agent.id) });
        setLinks(await readLinkedAgents());
      } else {
        const setup = await makeSetupCode(agent.id);
        setPending({ agent: agent.id, setup, until: Date.now() + setup.expires_in * 1000 });
      }
    } catch (failure) {
      failed(failure, "Couldn't connect it.");
    } finally {
      setWorking("");
    }
  }

  async function remove(agent: LinkedAgent) {
    setWorking(agent.id);
    setProblem("");
    try {
      setLinks(await unlinkAgent(agent.id));
      const rest = { ...notes };
      delete rest[agent.id];
      setNotes(rest);
    } catch (failure) {
      failed(failure, "Couldn't remove it.");
    } finally {
      setWorking("");
    }
  }

  async function copy(command: string) {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
    } catch {
      setProblem("Couldn't copy. Select the line and copy it yourself.");
    }
  }

  if (links === null) {
    if (problem) return <p className="error" role="alert">{problem}</p>;
    return null;
  }
  let how = "Connect gives you one line to paste in Terminal on the computer where you use Claude Code or Codex.";
  if (local) how = "Connect links the login on this computer and adds Mula's tools to Claude Code or Codex here.";
  let pendingApp = "Claude Code";
  if (pending?.agent === "codex") pendingApp = "Codex";
  let copyLabel = "Copy";
  if (copied) copyLabel = "Copied";
  return <div className="linked-agents">
    <p>Connect the Claude and ChatGPT accounts you use, one of each. Only a connected agent can answer your chats and use
      your projects&apos; tools from other apps (MCP). {how}</p>
    <ul>
      {links.agents.map((agent) => {
        let busy = "";
        if (working === agent.id) busy = "Connecting…";
        let label = "Connect";
        if (agent.linked) label = "Connect again";
        return <li key={agent.id}>
          <strong>{agent.name}</strong>
          <span>{busy || notes[agent.id] || linkStatus(agent)}</span>
          {agent.linked && <button type="button" className="text-button" disabled={working !== ""}
            onClick={() => void remove(agent)}>Remove</button>}
          <button type="button" className="text-button" disabled={working !== ""}
            onClick={() => void connect(agent)}>{label}</button>
        </li>;
      })}
    </ul>
    {pending && <div className="linked-agents-command" role="status">
      <p>Paste this in Terminal on your Mac or Linux computer. It needs git, Python 3.11+ and {pendingApp} signed in.
        It sets up Mula in ~/Mula, links your login, adds Mula&apos;s tools and starts Mula Connect. The code works once and
        expires in {Math.round(pending.setup.expires_in / 60)} minutes.</p>
      <code>{pending.setup.command}</code>
      <div>
        <button type="button" className="text-button" onClick={() => void copy(pending.setup.command)}>{copyLabel}</button>
        <button type="button" className="text-button" onClick={() => setPending(null)}>Cancel</button>
      </div>
      <p className="linked-agents-offline">Waiting for your computer…</p>
    </div>}
    {problem && <p className="error" role="alert">{problem}</p>}
  </div>;
}
