// Calls to /api/cli. Every call carries the page's project (projectFetch); the server checks the
// account may open it, and only ever runs a CLI in that project's own runs/ folder.
import type { CliBackend, CliBackends, CliEvent, CliOutputLine, CliRunStatus, CliRunView } from "../types.ts";
import { projectFetch } from "../../../common/services/project.ts";
import { readError } from "../../../common/services/readError.ts";

export const MAX_TASK = 8000;
// The server's run ids: 32 hex characters. Checked here so a bad id never builds a URL.
export const RUN_ID = /^[0-9a-f]{32}$/;
// Kept in the panel so a chatty CLI can't grow the page without bound; the log file has the rest.
export const MAX_LINES = 2000;

const FALLBACK = "The CLI runner couldn't do that. Please try again.";

async function request(path: string, init: RequestInit = {}) {
  const response = await projectFetch(path, { cache: "no-store", ...init });
  if (!response.ok) throw new Error(await readError(response, FALLBACK));
  return response;
}

function runPath(runId: string, action = "") {
  if (!RUN_ID.test(runId)) throw new Error("That run wasn't found.");
  return `/api/cli/runs/${runId}${action}`;
}

export async function listBackends(signal?: AbortSignal): Promise<CliBackends> {
  return (await request("/api/cli/backends", { signal })).json();
}

/** Starts one run. `allowWrite` is the owner's approval for this run only. */
export async function startRun(backend: string, task: string, allowWrite: boolean): Promise<string> {
  const body = JSON.stringify({ backend, task, allow_write: allowWrite });
  const response = await request("/api/cli/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body });
  const result = await response.json();
  if (!result || typeof result.runId !== "string" || !RUN_ID.test(result.runId)) throw new Error("The server sent a run Mula can't read.");
  return result.runId;
}

export async function getRun(runId: string, signal?: AbortSignal): Promise<CliRunView> {
  return (await request(runPath(runId), { signal })).json();
}

export async function cancelRun(runId: string): Promise<void> {
  await request(runPath(runId, "/cancel"), { method: "POST" });
}

export async function setKillSwitch(disabled: boolean): Promise<void> {
  await request("/api/cli/killswitch", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ disabled }) });
}

/** Reads the run's NDJSON events until the server ends the stream (the run finished) or `signal` aborts. */
export async function streamRun(runId: string, onEvent: (event: CliEvent) => void, signal?: AbortSignal): Promise<void> {
  const response = await request(runPath(runId, "/events"), { signal });
  if (!response.body) throw new Error("The server sent no output stream.");
  await readEventStream(response.body, onEvent);
}

/** Splits a byte stream into JSON lines; a chunk may end mid-line or mid-character. Pure, so it can be tested. */
export async function readEventStream(body: ReadableStream<Uint8Array>, onEvent: (event: CliEvent) => void): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  function handle(line: string) {
    if (!line.trim()) return;
    const event = parseEvent(line);
    if (event) onEvent(event);
  }
  try {
    while (true) {
      const result = await reader.read();
      if (result.done) break;
      pending += decoder.decode(result.value, { stream: true });
      let newline = pending.indexOf("\n");
      while (newline !== -1) {
        handle(pending.slice(0, newline));
        pending = pending.slice(newline + 1);
        newline = pending.indexOf("\n");
      }
    }
    pending += decoder.decode();
    handle(pending);
  } finally {
    // Cancelling the read also closes the proxy's upstream request when the page is left.
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

/** One event line, or null for anything that isn't a line or status event (a newer server may add kinds). */
export function parseEvent(line: string): CliEvent | null {
  let value: unknown;
  try {
    value = JSON.parse(line);
  } catch {
    return null;
  }
  if (!value || typeof value !== "object") return null;
  const event = value as Record<string, unknown>;
  if (event.type === "line" && typeof event.text === "string" && typeof event.seq === "number") {
    let stream: "stdout" | "stderr" = "stdout";
    if (event.stream === "stderr") stream = "stderr";
    return { type: "line", stream, text: event.text, seq: event.seq };
  }
  if (event.type === "status" && typeof event.status === "string" && typeof event.seq === "number") {
    let exitCode: number | null = null;
    if (typeof event.exitCode === "number") exitCode = event.exitCode;
    return { type: "status", status: event.status as CliRunStatus, exitCode, seq: event.seq };
  }
  return null;
}

/** Appends a line, dropping the oldest beyond MAX_LINES so the panel stays light. */
export function appendLine(lines: CliOutputLine[], line: CliOutputLine): CliOutputLine[] {
  const next = [...lines, line];
  if (next.length > MAX_LINES) return next.slice(next.length - MAX_LINES);
  return next;
}

/** Same rules as the server's NewRun, so a mistake shows before anything is sent. "" means fine. */
export function taskError(task: string): string {
  if (!task.trim()) return "Describe the task first.";
  if (task.length > MAX_TASK) return `Keep the task under ${MAX_TASK.toLocaleString("en-US")} characters.`;
  if (task.includes("\u0000")) return "The task has a character Mula can't send.";
  return "";
}

export function isRunning(status: CliRunStatus | null) {
  return status === "starting" || status === "running";
}

export const STATUS_WORDS: Record<CliRunStatus, string> = {
  starting: "Starting", running: "Running", succeeded: "Finished", failed: "Failed",
  cancelled: "Cancelled", timeout: "Timed out", output_limit: "Stopped: too much output", error: "Could not start",
};

/** The backend a form should preselect: the first one that is ready, else "". */
export function defaultBackend(backends: CliBackend[]): string {
  const ready = backends.find((backend) => backend.ready);
  if (ready) return ready.name;
  return "";
}
