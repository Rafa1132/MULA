"use client";

import { useEffect, useState } from "react";
import type { ConnectionList, NewConnection, PanelChoice } from "../services/mcp";
import { CLAUDE_APP, CLIENTS, claudeAppConnector, isSignInApp, connectAgent, connectorTag, disconnectAgent, listConnections, setupFor, whereToPaste } from "../services/mcp";

/**
 * Connect a coding agent: pick the agent, press Connect, paste what appears. Behind it Mula makes a key
 * that opens only this project's workspaces (its MCP server). The setup holding the key is shown this
 * once; connected agents are listed with Disconnect. What the agent may do follows your role here.
 */
export function AgentSetup({ projectId, onClose }: { projectId: string; onClose: () => void }) {
  const [client, setClient] = useState<PanelChoice>(CLAUDE_APP);
  const [list, setList] = useState<ConnectionList | null>(null);
  const [made, setMade] = useState<NewConnection | null>(null);
  const [copied, setCopied] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  // A fresh tag each time the panel opens (or on New address), so the Claude app never says the
  // address already exists. The panel only opens on a click, so this runs in the browser.
  const [tag, setTag] = useState(() => connectorTag());

  useEffect(() => {
    listConnections(projectId).then(setList).catch((failure: Error) => setError(failure.message));
  }, [projectId]);

  async function act(work: () => Promise<void>) {
    setWorking(true);
    setError("");
    try {
      await work();
      setList(await listConnections(projectId));
    } catch (failure) {
      let message = "That didn't work. Please try again.";
      if (failure instanceof Error) message = failure.message;
      setError(message);
    } finally {
      setWorking(false);
    }
  }

  function connect() {
    // Apps with their own sign-in need no key from here; the button isn't shown for them.
    if (isSignInApp(client)) return;
    const chosen = client;
    void act(async () => {
      setCopied(false);
      setMade(await connectAgent(projectId, chosen));
    });
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setError("Couldn't copy. Select the text and copy it yourself.");
    }
  }

  let setup = "";
  if (made) setup = setupFor(made.client, made.name, made.url, made.secret);
  let copyLabel = "Copy";
  if (copied) copyLabel = "Copied";
  let claudeApp: { url: string; name: string } | null = null;
  if (list) {
    try {
      claudeApp = claudeAppConnector(list.url, list.name, tag);
    } catch {
      // An address Mula can't tag (the plain one): show it as the server sent it.
      claudeApp = { url: list.url, name: list.name };
    }
  }
  let clientLabel = "agent";
  const chosen = CLIENTS.find((item) => item.id === client);
  if (chosen) clientLabel = chosen.label;

  return <div className="ws-panel" role="region" aria-label="Connect a coding agent">
    <div className="ws-panel-head"><strong>Connect a coding agent</strong><button className="text-button" onClick={onClose}>Close</button></div>
    <p>Let any AI app that speaks MCP use this project&apos;s workspaces and chats: Claude, ChatGPT, Codex, Cursor, VS Code, Gemini and more. Pick it, press Connect, and paste what appears.</p>
    {!made && <div className="ws-agent-pick">
      <div className="ws-agent-clients" role="radiogroup" aria-label="Which agent">
        {CLIENTS.map((item) => <button key={item.id} type="button" role="radio" aria-checked={client === item.id}
          className="ws-chip" onClick={() => { setClient(item.id); setCopied(false); }}>{item.label}</button>)}
      </div>
      {!isSignInApp(client) && <button className="ws-button" disabled={working} onClick={connect}>Connect {clientLabel}</button>}
    </div>}
    {!made && isSignInApp(client) && list && claudeApp && <div className="ws-agent-made">
      <p>{whereToPaste(client, claudeApp.name)}</p>
      <pre className="ws-code">{claudeApp.url}</pre>
      <div className="ws-actions">
        <button className="ws-button" onClick={() => void copy(claudeApp.url)}>{copyLabel}</button>
        <button className="text-button" onClick={() => { setTag(connectorTag()); setCopied(false); }}>New address</button>
      </div>
      <p className="ws-muted">Each address is new to the app, so it never says it already exists; they all open this project. Any other app that signs in to MCP servers works with this address too.</p>
      {list.url.startsWith("http://") && <p className="ws-muted">This Mula runs only on this computer, so apps that sign in online can&apos;t reach it. Use the hosted Mula for that.</p>}
    </div>}
    {made && <div className="ws-agent-made" role="status">
      <p>{whereToPaste(made.client, made.name)}</p>
      <pre className="ws-code">{setup}</pre>
      <div className="ws-actions">
        <button className="ws-button" onClick={() => void copy(setup)}>{copyLabel}</button>
        <button className="text-button" onClick={() => setMade(null)}>Done</button>
      </div>
      <p className="ws-muted">This holds the agent&apos;s key, so Mula shows it only now. Don&apos;t share it; it opens this project&apos;s workspaces as you. Lost it? Disconnect below and connect again.</p>
    </div>}
    {error && <p className="error" role="alert">{error}</p>}
    {list && list.connections.length > 0 && <ul className="ws-rows" aria-label="Connected agents">
      {list.connections.map((connection) => <li key={connection.id}>
        <span><strong>{connection.label}</strong><br /><span className="ws-muted">{lastUsed(connection.last_used)}</span></span>
        <button className="text-button" disabled={working} aria-label={`Disconnect ${connection.label}`}
          onClick={() => void act(() => disconnectAgent(projectId, connection.id))}>Disconnect</button>
      </li>)}
    </ul>}
    {list && <p className="ws-muted">Name: <code>{list.name}</code> · Server: <code>{list.url}</code>. As the owner or an editor your agent can also run and build workspaces; as a member it only reads them.</p>}
  </div>;
}

function lastUsed(value: string | null) {
  if (!value) return "Not used yet";
  return `Last used ${new Date(value).toLocaleString()}`;
}
