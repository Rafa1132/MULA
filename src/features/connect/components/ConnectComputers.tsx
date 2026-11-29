"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import type { KeyList } from "../services/connect";
import "../connect.css";
import { LABEL_LIMIT, createKey, keyStatus, listKeys, revokeKey, setupCommands } from "../services/connect";

// The helper talks to the Mula server itself, not to this web app's address.
const SERVER_URL = "http://127.0.0.1:8000";

/** Settings → Connect a computer: keys for the Mula Connect helper, each shown once. */
export default function ConnectComputers() {
  const [list, setList] = useState<KeyList | null>(null);
  const [label, setLabel] = useState("");
  const [secret, setSecret] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");

  async function reload() {
    setList(await listKeys());
  }

  useEffect(() => {
    reload().catch((failure: Error) => setError(failure.message));
  }, []);

  async function act(work: () => Promise<void>) {
    setWorking(true);
    setError("");
    try {
      await work();
      await reload();
    } catch (failure) {
      let message = "That didn't work. Please try again.";
      if (failure instanceof Error) message = failure.message;
      setError(message);
    } finally {
      setWorking(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      const made = await createKey(label);
      setSecret(made.secret);
      setLabel("");
    });
  }

  const active = (list?.keys ?? []).filter((key) => !key.revoked_at);
  return <div className="connect-computers">
    {list && <p className="connect-online" role="status">
      {list.online && "Mula Connect is running on one of your computers."}
      {!list.online && "None of your computers is connected right now."}
    </p>}
    {secret && <div className="connect-secret" role="alert">
      <p><strong>Copy this key now.</strong> Mula won&apos;t show it again.</p>
      <code>{secret}</code>
      <p>On that computer, in the Mula folder, run these and paste the key when the first line waits:</p>
      <pre>{setupCommands(SERVER_URL)}</pre>
      <button type="button" className="account-toggle" onClick={() => setSecret("")}>I&apos;ve copied it</button>
    </div>}
    {active.length > 0 && <ul className="connect-keys">
      {active.map((key) => <li key={key.id}>
        <strong>{key.label}</strong>
        <span>{keyStatus(key)}</span>
        <button type="button" className="text-button" disabled={working} aria-label={`Revoke ${key.label}`}
          onClick={() => void act(() => revokeKey(key.id))}>Revoke</button>
      </li>)}
    </ul>}
    <form className="connect-add" onSubmit={submit}>
      <label htmlFor="connect-label">Name the computer</label>
      <div className="connect-add-row">
        <input id="connect-label" value={label} maxLength={LABEL_LIMIT} placeholder="My laptop" autoComplete="off"
          onChange={(event) => setLabel(event.target.value)} disabled={working} />
        <button type="submit" className="account-submit" disabled={working || !label.trim()}>Make a key</button>
      </div>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}
