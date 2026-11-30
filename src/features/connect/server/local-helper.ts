// "Connect this computer": the local web app starts Mula Connect for you, so nobody copies a key into a
// terminal. This runs in the web app's own server process (Next.js), which is on the person's computer
// whenever a local launcher started it (run-remote.sh, run-claude-chat.sh: MULA_LOCAL_CONNECT=true).
// A copy of the web app hosted on a server never sets that, so it can never start programs.
//
// The key is made with the person's own sign-in, kept in .runtime/connect/<username>.key (owner-only,
// git-ignored) and reused on the next start; it never reaches the browser, a log or a command line.
import { spawn } from "node:child_process";
import type { ChildProcess } from "node:child_process";
import { chmodSync, createWriteStream, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { hostname } from "node:os";
import { join } from "node:path";
import { backendUrl } from "../../../common/services/server-proxy.ts";

const KEY_PATTERN = /^mula_connect_[A-Za-z0-9_-]{20,80}$/;
const USERNAME_PATTERN = /^[a-z0-9_.-]{1,64}$/;
const LOCAL_HOSTS = new Set(["127.0.0.1", "localhost"]);
const ONLINE_WAIT_MS = 15_000;
const LABEL_CHARS = 60;

export type LocalStatus = { available: boolean; running: boolean; online: boolean; detail?: string };

type Helper = { username: string; process: ChildProcess; stopped: string };
// Kept on globalThis so the dev server's module reloads see the same helper instead of starting another.
const state = globalThis as typeof globalThis & { mulaLocalHelper?: Helper; mulaLocalHelperExitHook?: boolean };

export function localConnectAvailable() {
  return process.env.MULA_LOCAL_CONNECT === "true";
}

/** Only this computer's own browser tab may ask: the address must be the loopback, and a change must
 * come from that same page (Origin). A site that points its name at 127.0.0.1 (DNS rebinding) fails
 * the host check, and has no Mula sign-in cookie anyway. */
export function isLocalRequest(request: Request) {
  let host: URL;
  try {
    host = new URL(`http://${request.headers.get("host") ?? ""}`);
  } catch {
    return false;
  }
  if (!LOCAL_HOSTS.has(host.hostname)) return false;
  if (request.method === "GET") return true;
  const origin = request.headers.get("origin");
  if (!origin) return false;
  try {
    return new URL(origin).host === host.host;
  } catch {
    return false;
  }
}

/** Where a person's key is kept; null for a username that isn't plainly safe as a file name. */
export function keyFile(root: string, username: string) {
  if (!USERNAME_PATTERN.test(username) || username.startsWith(".")) return null;
  return join(root, ".runtime", "connect", `${username}.key`);
}

function helperRunning(username: string) {
  const helper = state.mulaLocalHelper;
  if (!helper || helper.username !== username) return false;
  return helper.process.exitCode === null && helper.process.signalCode === null;
}

async function backend(path: string, init: RequestInit) {
  return fetch(`${backendUrl()}${path}`, { ...init, cache: "no-store", signal: AbortSignal.timeout(15_000) });
}

/** The signed-in person, from the browser's own cookie; null when signed out. */
async function signedIn(cookie: string): Promise<string | null> {
  const response = await backend("/api/auth/me", { headers: { Cookie: cookie } });
  if (!response.ok) return null;
  const account = await response.json();
  if (typeof account?.username !== "string") return null;
  return account.username;
}

async function helperOnline(cookie: string) {
  const response = await backend("/api/connect/keys", { headers: { Cookie: cookie } });
  if (!response.ok) return false;
  return (await response.json())?.online === true;
}

/** A saved key that still works for this person (not revoked, same account), else null. */
async function savedKey(path: string, username: string) {
  if (!existsSync(path)) return null;
  const key = readFileSync(path, "utf8").trim();
  if (!KEY_PATTERN.test(key)) return null;
  const response = await backend("/api/connect/me", { headers: { Authorization: `Bearer ${key}` } });
  if (!response.ok) return null;
  if ((await response.json())?.username !== username) return null;
  return key;
}

async function newKey(cookie: string, path: string) {
  const label = `${hostname() || "This computer"} (automatic)`.slice(0, LABEL_CHARS);
  const response = await backend("/api/connect/keys", {
    method: "POST", headers: { Cookie: cookie, "Content-Type": "application/json" }, body: JSON.stringify({ label }),
  });
  if (!response.ok) {
    let detail = "Mula couldn't make a key for this computer.";
    try {
      const failure = await response.json();
      if (typeof failure.detail === "string") detail = failure.detail;
    } catch {
      // Not JSON; the general message stands.
    }
    throw new Error(detail);
  }
  const key = (await response.json())?.secret;
  if (typeof key !== "string" || !KEY_PATTERN.test(key)) throw new Error("Mula sent a key this computer can't use.");
  mkdirSync(join(path, ".."), { recursive: true, mode: 0o700 });
  writeFileSync(path, key + "\n", { mode: 0o600 });
  chmodSync(path, 0o600);
  return key;
}

function stopHelper() {
  const helper = state.mulaLocalHelper;
  if (helper && helper.process.exitCode === null) helper.process.kill();
  state.mulaLocalHelper = undefined;
}

/** The backend's own Python: a venv keeps it in `Scripts\python.exe` on Windows, `bin/python` elsewhere. */
export function venvPython(root: string, platform: string = process.platform) {
  if (platform === "win32") return join(root, "server", ".venv", "Scripts", "python.exe");
  return join(root, "server", ".venv", "bin", "python");
}

function startHelper(root: string, username: string, key: string) {
  const python = venvPython(root);
  const script = join(root, "server", "scripts", "mula_connect.py");
  if (!existsSync(python) || !existsSync(script)) {
    throw new Error("Mula Connect needs Mula's Python setup on this computer (server/.venv). Follow server/README.md, then try again.");
  }
  stopHelper();
  const logs = join(root, ".runtime", "logs");
  mkdirSync(logs, { recursive: true });
  const log = createWriteStream(join(logs, "connect.log"), { flags: "a" });
  // The key goes in the helper's environment only, never its arguments (process lists show those).
  const child = spawn(python, [script], {
    cwd: root, env: { ...process.env, MULA_CONNECT_KEY: key, MULA_URL: backendUrl() }, stdio: ["ignore", "pipe", "pipe"],
  });
  child.stdout?.pipe(log);
  child.stderr?.pipe(log);
  const helper: Helper = { username, process: child, stopped: "" };
  child.on("exit", (code) => {
    helper.stopped = `Mula Connect stopped (exit ${code ?? "signal"}). See .runtime/logs/connect.log.`;
  });
  child.on("error", (error) => {
    helper.stopped = `Mula Connect couldn't start: ${error.message}`;
  });
  state.mulaLocalHelper = helper;
  // The helper belongs to this web app: when the web app quits, so does the helper.
  if (!state.mulaLocalHelperExitHook) {
    state.mulaLocalHelperExitHook = true;
    process.on("exit", stopHelper);
  }
}

async function waitUntilOnline(cookie: string, username: string) {
  const deadline = Date.now() + ONLINE_WAIT_MS;
  while (Date.now() < deadline) {
    if (await helperOnline(cookie)) return true;
    if (!helperRunning(username)) return false;
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  return false;
}

/** Whether this computer can connect itself, and whether the helper runs and the server sees it. */
export async function localStatus(cookie: string, root: string): Promise<LocalStatus> {
  if (!localConnectAvailable()) return { available: false, running: false, online: false };
  const username = await signedIn(cookie);
  if (username === null) return { available: true, running: false, online: false, detail: "Sign in first." };
  const running = helperRunning(username);
  const online = await helperOnline(cookie);
  let detail: string | undefined;
  const helper = state.mulaLocalHelper;
  if (!running && helper?.username === username && helper.stopped) detail = helper.stopped;
  return { available: true, running, online, detail };
}

/**
 * Starts Mula Connect for the signed-in person, reusing their saved key or making one. With
 * `onlyIfSaved`, nothing new is made (the quiet reconnect when a project page opens).
 */
export async function connectThisComputer(cookie: string, root: string, onlyIfSaved: boolean): Promise<LocalStatus> {
  if (!localConnectAvailable()) throw new Error("This copy of Mula can't start programs on a computer.");
  const username = await signedIn(cookie);
  if (username === null) throw new Error("Sign in first.");
  const path = keyFile(root, username);
  if (path === null) throw new Error("This account's name can't be used for a saved key.");
  if (!helperRunning(username)) {
    let key = await savedKey(path, username);
    if (key === null) {
      if (onlyIfSaved) return localStatus(cookie, root);
      key = await newKey(cookie, path);
    }
    startHelper(root, username, key);
  }
  await waitUntilOnline(cookie, username);
  return localStatus(cookie, root);
}

// One-click Connect (Settings → Coding agents → Connect): link this computer's Claude or ChatGPT login
// and add every project's Mula tools to Claude Code or Codex, by running `mula_connect.py --setup`
// once (server/src/features/connect/agent_setup.py), then make sure Mula Connect keeps running.
export const AGENTS = ["claude", "codex"] as const;
export type Agent = (typeof AGENTS)[number];
export type AgentStatus = { linked: boolean; login: string | null; problem: string | null };
export type AddedServer = { project: string; name: string; agent: string };
export type SkippedServer = AddedServer & { reason: string };
export type SetupResult = { agents: Record<string, AgentStatus>; added: AddedServer[]; skipped: SkippedServer[] };

const SETUP_WAIT_MS = 90_000;
const OUTPUT_CHARS = 200_000;

export function isAgent(value: unknown): value is Agent {
  return typeof value === "string" && (AGENTS as readonly string[]).includes(value);
}

function text(value: unknown) {
  if (typeof value === "string") return value;
  return "";
}

/** The last line `--setup` printed, as a checked result; throws when it isn't one. */
export function setupResult(stdout: string): SetupResult {
  const lines = stdout.trim().split("\n");
  let raw: unknown;
  try {
    raw = JSON.parse(lines[lines.length - 1] ?? "");
  } catch {
    throw new Error("Mula Connect didn't say what it set up. See .runtime/logs/connect.log.");
  }
  if (typeof raw !== "object" || raw === null) throw new Error("Mula Connect sent an answer this page can't read.");
  const result = raw as { agents?: unknown; added?: unknown; skipped?: unknown };
  const agents: Record<string, AgentStatus> = {};
  if (typeof result.agents === "object" && result.agents !== null) {
    for (const [agent, status] of Object.entries(result.agents as Record<string, Record<string, unknown>>)) {
      if (!isAgent(agent) || typeof status !== "object" || status === null) continue;
      let login: string | null = null;
      if (typeof status.login === "string") login = status.login;
      let problem: string | null = null;
      if (typeof status.problem === "string") problem = status.problem;
      agents[agent] = { linked: status.linked === true, login, problem };
    }
  }
  const list = (value: unknown) => {
    if (!Array.isArray(value)) return [];
    return value.filter((item) => typeof item === "object" && item !== null);
  };
  const added = list(result.added).map((item) => ({ project: text(item.project), name: text(item.name), agent: text(item.agent) }));
  const skipped = list(result.skipped).map((item) => ({
    project: text(item.project), name: text(item.name), agent: text(item.agent), reason: text(item.reason),
  }));
  return { agents, added, skipped };
}

/** Runs `mula_connect.py --setup <agent>` with the computer key in its environment only. */
function runSetup(root: string, key: string, agent: Agent): Promise<SetupResult> {
  const python = venvPython(root);
  const script = join(root, "server", "scripts", "mula_connect.py");
  if (!existsSync(python) || !existsSync(script)) {
    throw new Error("Connect needs Mula's Python setup on this computer (server/.venv). Follow server/README.md, then try again.");
  }
  return new Promise((resolve, reject) => {
    const child = spawn(python, [script, "--setup", agent], {
      cwd: root, env: { ...process.env, MULA_CONNECT_KEY: key, MULA_URL: backendUrl() }, stdio: ["ignore", "pipe", "pipe"],
    });
    let stdout = "";
    let stderr = "";
    child.stdout?.on("data", (chunk) => { stdout = (stdout + chunk).slice(-OUTPUT_CHARS); });
    child.stderr?.on("data", (chunk) => { stderr = (stderr + chunk).slice(-OUTPUT_CHARS); });
    const timer = setTimeout(() => child.kill(), SETUP_WAIT_MS);
    child.on("error", (error) => {
      clearTimeout(timer);
      reject(new Error(`Mula Connect couldn't start: ${error.message}`));
    });
    child.on("close", (code) => {
      clearTimeout(timer);
      if (code !== 0) {
        // stderr is the helper's own message (it never prints the key); its last line says what went wrong.
        const last = stderr.trim().split("\n").pop() || "Mula Connect stopped before it finished.";
        reject(new Error(last.slice(0, 300)));
        return;
      }
      try {
        resolve(setupResult(stdout));
      } catch (error) {
        reject(error);
      }
    });
  });
}

export async function connectAgent(cookie: string, root: string, agent: Agent): Promise<SetupResult> {
  if (!localConnectAvailable()) throw new Error("This copy of Mula can't start programs on a computer.");
  const username = await signedIn(cookie);
  if (username === null) throw new Error("Sign in first.");
  const path = keyFile(root, username);
  if (path === null) throw new Error("This account's name can't be used for a saved key.");
  let key = await savedKey(path, username);
  if (key === null) key = await newKey(cookie, path);
  const result = await runSetup(root, key, agent);
  // Mula's tools and chats on this computer go through the long-running helper, so start it too.
  if (!helperRunning(username)) startHelper(root, username, key);
  return result;
}
