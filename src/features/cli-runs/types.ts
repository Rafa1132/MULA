// What /api/cli sends (server/src/features/cli_adapters). Backends are the CLIs Mula can run for one
// task: Claude Code, Codex CLI, or a generic command from backends.json.

// needs_setup: not installed (or no verified invocation). installed: installed, login not confirmed.
// logged_in: installed and logged in. error: the status check itself failed.
export type CliState = "needs_setup" | "installed" | "logged_in" | "error";

export type CliChecklistItem = { label: string; done: boolean; command?: string };

export type CliBackend = {
  name: string;
  label: string;
  state: CliState;
  detail: string;
  checklist: CliChecklistItem[];
  // The exact command the owner must run next (for example the login), or "". Mula never runs it.
  command: string;
  hint: string;
  // The server says a run can start now.
  ready: boolean;
};

export type CliBackends = { backends: CliBackend[]; disabled: boolean };

export type CliRunStatus = "starting" | "running" | "succeeded" | "failed" | "cancelled" | "timeout" | "output_limit" | "error";

export type CliEvent =
  | { type: "line"; stream: "stdout" | "stderr"; text: string; seq: number }
  | { type: "status"; status: CliRunStatus; exitCode?: number | null; seq: number };

export type CliRunView = {
  runId: string;
  backend: string;
  status: CliRunStatus;
  exitCode: number | null;
  finalMessage: string;
  artifacts: string[];
  write: boolean;
  // Where the run's files are, on the computer running Mula.
  folder: string;
};

export type CliOutputLine = { stream: "stdout" | "stderr"; text: string };
