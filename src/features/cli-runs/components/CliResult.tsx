"use client";

import { useState } from "react";
import type { CliRunView } from "../types";
import { STATUS_WORDS } from "../services/cliRuns";

/** The finished run: final message, how it ended, files it left, and where its folder is. */
export default function CliResult({ view }: { view: CliRunView }) {
  const [copied, setCopied] = useState(false);

  async function copyFolder() {
    try {
      await navigator.clipboard.writeText(view.folder);
      setCopied(true);
    } catch {
      // The path stays selectable on the page if the browser refuses clipboard access.
      setCopied(false);
    }
  }

  let exit = "No exit code (the run was stopped)";
  if (view.exitCode !== null) exit = `Exit code ${view.exitCode}`;
  let message = <p className="cli-muted">The CLI sent no final message.</p>;
  if (view.finalMessage) message = <pre className="cli-final">{view.finalMessage}</pre>;
  let copyLabel = "Copy path";
  if (copied) copyLabel = "Copied";
  return <section className="cli-result" aria-labelledby="cli-result-title">
    <h3 id="cli-result-title">Result</h3>
    <p className="cli-result-meta">{STATUS_WORDS[view.status]} · {exit} · {view.write && "write approved"}{!view.write && "read-only"}</p>
    {message}
    {view.artifacts.length > 0 && <>
      <h4>Files left in the run folder</h4>
      <ul className="cli-artifacts">{view.artifacts.map((file) => <li key={file}><code>{file}</code></li>)}</ul>
    </>}
    <div className="cli-folder">
      <span>Run folder</span>
      <code>{view.folder}</code>
      <button type="button" className="text-button" onClick={() => { void copyFolder(); }}>{copyLabel}</button>
    </div>
  </section>;
}
