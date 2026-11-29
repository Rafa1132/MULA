"use client";

import { useEffect, useState } from "react";
import { linkAgent, linkStatus, readLinkedAgents, unlinkAgent } from "../services/connect";
import type { LinkedAgent, LinkedAgents as Links } from "../services/connect";
import "../connect.css";

/**
 * Settings → Coding agents: link your own Claude and ChatGPT logins to your Mula account (server:
 * connect/linking.py). Nothing is linked until you add it. Add reads which login Mula Connect sees on
 * your computer, so the helper must be running. A link lets that agent answer your chats and use the
 * workspace tools over MCP; Remove stops both at once.
 */
export default function LinkedAgents() {
  const [links, setLinks] = useState<Links | null>(null);
  const [working, setWorking] = useState("");
  const [problem, setProblem] = useState("");

  useEffect(() => {
    readLinkedAgents().then(setLinks).catch((failure: Error) => setProblem(failure.message));
  }, []);

  async function act(agent: LinkedAgent) {
    setWorking(agent.id);
    setProblem("");
    try {
      if (agent.linked) {
        setLinks(await unlinkAgent(agent.id));
      } else {
        setLinks(await linkAgent(agent.id));
      }
    } catch (failure) {
      let message = "Couldn't change it.";
      if (failure instanceof Error) message = failure.message;
      setProblem(message);
    } finally {
      setWorking("");
    }
  }

  if (links === null) {
    if (problem) return <p className="error" role="alert">{problem}</p>;
    return null;
  }
  return <div className="linked-agents">
    <p>Link the Claude and ChatGPT accounts you use, one of each. Only a linked agent can answer your chats and use this
      project&apos;s tools from other apps (MCP). Adding one needs Mula Connect running on your computer.</p>
    {!links.online && <p className="linked-agents-offline" role="status">Mula Connect isn&apos;t running on your computer, so nothing can be added right now.</p>}
    <ul>
      {links.agents.map((agent) => {
        let action = "Add";
        if (agent.linked) action = "Remove";
        return <li key={agent.id}>
          <strong>{agent.name}</strong>
          <span>{linkStatus(agent)}</span>
          <button type="button" className="text-button" disabled={working !== "" || (!agent.linked && !links.online)}
            onClick={() => void act(agent)}>{action}</button>
        </li>;
      })}
    </ul>
    {problem && <p className="error" role="alert">{problem}</p>}
  </div>;
}
