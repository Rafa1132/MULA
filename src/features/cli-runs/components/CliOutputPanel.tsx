"use client";

import { useEffect, useRef } from "react";
import type { CliOutputLine, CliRunStatus } from "../types";
import { isRunning, STATUS_WORDS } from "../services/cliRuns";

type Props = {
  lines: CliOutputLine[];
  status: CliRunStatus | null;
  cancelling: boolean;
  onCancel: () => void;
};

/** The run's live output. Stays scrolled to the newest line unless the owner scrolled up to read. */
export default function CliOutputPanel({ lines, status, cancelling, onCancel }: Props) {
  const log = useRef<HTMLPreElement>(null);
  const following = useRef(true);

  useEffect(() => {
    const element = log.current;
    if (element && following.current) element.scrollTop = element.scrollHeight;
  }, [lines]);

  function onScroll() {
    const element = log.current;
    if (!element) return;
    following.current = element.scrollHeight - element.scrollTop - element.clientHeight < 24;
  }

  if (!status) return null;
  let word = STATUS_WORDS[status];
  if (cancelling) word = "Cancelling";
  return <section className="cli-output" aria-labelledby="cli-output-title">
    <header className="cli-output-head">
      <h3 id="cli-output-title">Live output</h3>
      <span className="cli-status" data-status={status} role="status"><span className="cli-dot" aria-hidden="true" />{word}</span>
      {isRunning(status) && <button type="button" className="text-button" onClick={onCancel} disabled={cancelling}>Cancel</button>}
    </header>
    <pre ref={log} className="cli-log" tabIndex={0} role="log" aria-live="polite" aria-label="Output from the CLI" onScroll={onScroll}>
      {lines.length === 0 && <span className="cli-muted">Waiting for output…</span>}
      {lines.map((line, index) => <span key={index} className="cli-line" data-stream={line.stream}>{line.text}{"\n"}</span>)}
    </pre>
  </section>;
}
