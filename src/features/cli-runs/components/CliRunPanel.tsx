"use client";

import { useEffect, useRef, useState } from "react";
import type { CliBackends, CliOutputLine, CliRunStatus, CliRunView } from "../types";
import { appendLine, cancelRun, getRun, isRunning, listBackends, setKillSwitch, startRun, streamRun } from "../services/cliRuns";
import CliOutputPanel from "./CliOutputPanel";
import CliResult from "./CliResult";
import CliTaskForm from "./CliTaskForm";
import "../cli-runs.css";

/**
 * Run one task with a CLI backend: pick the backend, describe the task, watch the output, cancel if
 * needed, read the result. One run at a time per page; the server enforces limits and approvals.
 */
export default function CliRunPanel() {
  const [data, setData] = useState<CliBackends | null>(null);
  const [error, setError] = useState("");
  const [runId, setRunId] = useState<string | null>(null);
  const [status, setStatus] = useState<CliRunStatus | null>(null);
  const [lines, setLines] = useState<CliOutputLine[]>([]);
  const [result, setResult] = useState<CliRunView | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const stream = useRef<AbortController | null>(null);

  async function loadBackends(signal?: AbortSignal) {
    try {
      setData(await listBackends(signal));
    } catch (failure) {
      if (!signal?.aborted) setError((failure as Error).message);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void loadBackends(controller.signal);
    // Leaving the page stops reading the output; the run itself keeps its own limits and finishes.
    return () => { controller.abort(); stream.current?.abort(); };
  }, []);

  async function run(backend: string, task: string, allowWrite: boolean) {
    setError("");
    setResult(null);
    setLines([]);
    setCancelling(false);
    setStatus("starting");
    let id: string;
    try {
      id = await startRun(backend, task, allowWrite);
    } catch (failure) {
      setStatus(null);
      setError((failure as Error).message);
      return;
    }
    setRunId(id);
    const controller = new AbortController();
    stream.current = controller;
    try {
      await streamRun(id, (event) => {
        if (event.type === "line") setLines((current) => appendLine(current, { stream: event.stream, text: event.text }));
        if (event.type === "status") setStatus(event.status);
      }, controller.signal);
    } catch (failure) {
      if (!controller.signal.aborted) setError((failure as Error).message);
    }
    if (controller.signal.aborted) return;
    try {
      const view = await getRun(id);
      setResult(view);
      setStatus(view.status);
    } catch (failure) {
      setError((failure as Error).message);
    }
    setCancelling(false);
  }

  async function cancel() {
    if (!runId) return;
    setCancelling(true);
    try {
      await cancelRun(runId);
    } catch (failure) {
      setCancelling(false);
      setError((failure as Error).message);
    }
  }

  async function flipKillSwitch(disabled: boolean) {
    setError("");
    try {
      await setKillSwitch(disabled);
      await loadBackends();
    } catch (failure) {
      setError((failure as Error).message);
    }
  }

  if (!data) {
    if (error) return <p className="error" role="alert">{error}</p>;
    return <p role="status"><span className="shimmer">Checking the CLI backends…</span></p>;
  }
  const running = isRunning(status);
  return <section className="cli-panel" aria-labelledby="cli-panel-title">
    <header className="cli-panel-head">
      <h2 id="cli-panel-title">Run a task with a CLI</h2>
      {!data.disabled && <button type="button" className="text-button" onClick={() => { void flipKillSwitch(true); }}>Switch off all CLI runs</button>}
    </header>
    <p className="cli-help">One task in, one result out. The CLI runs in its own folder under this project and uses your own login on this computer.</p>
    {data.disabled && <div className="cli-killed" role="status">
      <strong>CLI runs are switched off for this project.</strong>
      <button type="button" className="account-submit" onClick={() => { void flipKillSwitch(false); }}>Switch back on</button>
    </div>}
    {error && <p className="error" role="alert">{error}</p>}
    <CliTaskForm backends={data.backends} locked={running || data.disabled} onRun={(backend, task, allowWrite) => { void run(backend, task, allowWrite); }} />
    <CliOutputPanel lines={lines} status={status} cancelling={cancelling} onCancel={() => { void cancel(); }} />
    {result && !running && <CliResult view={result} />}
  </section>;
}
