# CLI adapters

Runs a command-line AI tool (Claude Code, Codex CLI, or any configured command) as a **one-shot task**: one task in, one result out. The rest of Mula talks only to the `Adapter` interface in `adapter.py` and gets an adapter from `registry.get_adapter(name)`; it never imports a specific CLI.

```
start(task, workdir, options) -> run_id
stream(run_id)                -> events: {"type":"line","stream":"stdout|stderr","text"} and {"type":"status","status"}
cancel(run_id)
result(run_id)                -> {exitCode, finalMessage, artifacts[], status, runId}
```

## Files

| File | Role |
| --- | --- |
| `backends.json` | The **only** place a CLI's exact invocation lives: argv for read-only and write mode, how the task is delivered, env allowlist, timeout, output cap, login check. |
| `backends.py` | Loads and validates `backends.json`. |
| `adapter.py` | `Adapter` interface and the one engine (`CliAdapter`) plus `ClaudeCodeAdapter`, `CodexAdapter`, `GenericAdapter`. |
| `safety.py` | Child environment, secret scrubbing, workspace/run-folder checks, write approval, kill-switch flag. |
| `parsers.py` | Live lines and final message from a CLI's output (`claude-stream-json`, `plain-text`). |
| `registry.py` | `get_adapter`, `switch_off` / `switch_on` (the kill switch). |
| `service.py`, `routes.py` | Project-scoped HTTP API under `/api/cli`. |

## How a run is kept safe

- **No shell.** The CLI is started with an argument list. The task goes to standard input (`task_via: stdin`) or becomes one argument after `--` (`task_via: argv`), so task text can't become a flag or a command.
- **Own folder.** `workspaces/<project>/runs/<run_id>/` is the working directory (created `0700`). The workspace can never be the repository root, the home directory or `/`.
- **Own environment.** The child gets a fresh environment built from the backend's `env_allow` list. Names containing KEY, TOKEN, SECRET, PASSWORD, OPENROUTER, ANTHROPIC, OPENAI, HERMES or `MULA_` are dropped even if allowed, so the OpenRouter key and Mula's keys never reach a CLI.
- **Process group.** Each CLI runs in its own session; cancel, timeout and the output cap kill the whole group (SIGTERM, then SIGKILL).
- **Read-only by default.** A run writes only with `RunOptions(write=True, approval=...)`. The approval is the project owner's, for that one run, and is recorded in `run.json`. Extra writable folders (`write_dirs`) need an approved run and may not be the repo root, home or `/`.
- **Kill switch.** `switch_off(workspace)` blocks new runs and cancels live ones; the flag is the file `cli_adapters_disabled` in the workspace folder.
- **Log.** `run.json` holds backend, a 120-character task summary, start/end, exit code, approval and the final message; `output.log` holds capped, secret-scrubbed output. No environment, no file contents.

## Credentials

Each CLI uses its own login (`claude auth login`, `codex login`). Mula checks status (`claude auth status --json`) and shows the exact command to run, but never logs in for the owner and never copies credential files.

## Codex CLI

`codex` was not installed when this was written, so its flags could not be read from `codex exec --help`. Its entry in `backends.json` has no argument lists, which makes it show as "needs setup" and refuse to start. Fill in `read_only_args`, `write_args` and `status_args` from the installed version's `--help`; do not guess them.

## Tests

```bash
cd server && .venv/bin/python -m unittest src.features.cli_adapters.tests.test_adapters src.features.cli_adapters.tests.test_routes
```

They use a stand-in CLI (`tests/support/fake_cli.py`); no network, model or login is involved.
