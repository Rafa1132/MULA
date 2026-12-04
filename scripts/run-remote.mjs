#!/usr/bin/env node
// Run this repo's frontend against the shared Mula backend over HTTPS: no backend, database, SSH key
// or model on this computer. Plain Node.js with no packages, so it works the same on macOS, Linux
// and Windows. Start it with any of:
//
//   ./run-remote.sh              (macOS, Linux, WSL, Git Bash)
//   run-remote.cmd               (Windows: double-click, or type it in PowerShell or cmd)
//   npm run remote               (anywhere)
//
// Options: --no-open (don't open the browser). MULA_REMOTE_URL=https://<host> picks another Mula
// backend. Creating an account needs an invite code from whoever runs the backend. Ctrl+C stops the
// frontend. The log goes to .runtime/logs/client.log.
//
// Some networks (office or campus firewalls such as FortiGate) intercept HTTPS and answer with their
// own certificate, which this launcher rightly refuses. When that happens and this computer has the
// VPS's SSH key (MULA_VPS_KEY, default ~/.ssh/mula_vps), it reaches the backend through an SSH tunnel
// instead, since such firewalls usually let SSH through. MULA_VPS=user@host names the VPS; for the
// default backend it is known. Without a key it explains what to try.
import { spawn } from "node:child_process";
import { createWriteStream, existsSync, mkdirSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

// The shared backend (docker-compose.vps.yml, profile "public"). Only /api/* and /health answer there.
export const DEFAULT_REMOTE_URL = "https://43-173-36-209.sslip.io";
export const APP_URL = "http://127.0.0.1:3000";
// The VPS behind DEFAULT_REMOTE_URL, for the SSH fallback. Another backend needs MULA_VPS.
export const DEFAULT_VPS = "ubuntu@43.173.36.209";
// Where the SSH tunnel brings the VPS backend on this computer (same port as scripts/vps-tunnel.sh).
export const TUNNEL_URL = "http://127.0.0.1:8000";
const TUNNEL_SECONDS = 30;
// Node's TLS error codes for a certificate this computer doesn't trust: what an intercepting
// firewall's certificate produces. Anything else (DNS, refused, timeout) is "unreachable".
const UNTRUSTED_CERTIFICATE = new Set([
  "SELF_SIGNED_CERT_IN_CHAIN", "DEPTH_ZERO_SELF_SIGNED_CERT", "UNABLE_TO_VERIFY_LEAF_SIGNATURE",
  "UNABLE_TO_GET_ISSUER_CERT_LOCALLY", "UNABLE_TO_GET_ISSUER_CERT", "CERT_UNTRUSTED", "ERR_TLS_CERT_ALTNAME_INVALID",
]);
const MIN_NODE_MAJOR = 20;
const READY_SECONDS = 120;

const projectDir = join(dirname(fileURLToPath(import.meta.url)), "..");
const logDir = join(projectDir, ".runtime", "logs");
const nextBin = join(projectDir, "node_modules", "next", "dist", "bin", "next");

/** The options this launcher takes; throws on anything else. */
export function parseArgs(args) {
  const options = { open: true, help: false };
  for (const arg of args) {
    if (arg === "--no-open") options.open = false;
    else if (arg === "-h" || arg === "--help") options.help = true;
    else throw new Error(`unknown option ${arg} (see --help)`);
  }
  return options;
}

/** The backend address without a trailing slash. The proxy sends sign-in cookies there, so it must
 * be HTTPS; plain HTTP only for this computer. */
export function checkRemoteUrl(value) {
  const url = value.trim().replace(/\/+$/, "");
  const https = /^https:\/\/[A-Za-z0-9.-]+(:[0-9]+)?$/.test(url);
  const local = /^http:\/\/(127\.0\.0\.1|localhost)(:[0-9]+)?$/.test(url);
  if (!https && !local) throw new Error(`MULA_REMOTE_URL must be https://<host> (got '${value}').`);
  return url;
}

/** "certificate" when a failed request's cause is an untrusted certificate, else "unreachable". */
export function failureKind(error) {
  const code = error?.cause?.code;
  if (typeof code === "string" && UNTRUSTED_CERTIFICATE.has(code)) return "certificate";
  return "unreachable";
}

/** Where to open the SSH fallback, or null when there is none: the VPS (MULA_VPS, or the known one
 * behind the default backend) and its key file. Validated, since both go on ssh's command line. */
export function tunnelTarget(env, remoteUrl, home = homedir()) {
  let target = env.MULA_VPS || "";
  if (target === "" && remoteUrl === DEFAULT_REMOTE_URL) target = DEFAULT_VPS;
  if (target === "") return null;
  if (!/^[A-Za-z0-9._-]+@[A-Za-z0-9.:-]+$/.test(target)) throw new Error(`MULA_VPS must be user@host (got '${target}').`);
  let key = env.MULA_VPS_KEY || "";
  if (key === "") key = join(home, ".ssh", "mula_vps");
  return { target, key };
}

/** {status, problem} of a GET: status 0 with problem "certificate" or "unreachable" when it failed. */
async function probe(url, seconds = 10) {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(seconds * 1000), redirect: "manual" });
    await response.body?.cancel();
    return { status: response.status, problem: null };
  } catch (error) {
    return { status: 0, problem: failureKind(error) };
  }
}

/** Status code of a GET, or 0 when nothing answers in time. */
async function statusOf(url, seconds = 10) {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(seconds * 1000), redirect: "manual" });
    await response.body?.cancel();
    return response.status;
  } catch {
    return 0;
  }
}

// npm is a .cmd file on Windows, which Node only starts through a shell. The arguments are fixed
// strings, so the shell never sees anything from outside.
function installFrontend() {
  return new Promise((resolve, reject) => {
    const windows = process.platform === "win32";
    let command = "npm";
    if (windows) command = "npm.cmd";
    const child = spawn(command, ["ci", "--no-audit", "--no-fund"], { cwd: projectDir, stdio: "inherit", shell: windows });
    child.on("error", reject);
    child.on("exit", (code) => {
      if (code === 0) resolve();
      else reject(new Error(`npm ci failed (exit ${code}). Fix the error above, then run this again.`));
    });
  });
}

function openBrowser(url) {
  let command = "xdg-open";
  let args = [url];
  if (process.platform === "darwin") command = "open";
  if (process.platform === "win32") {
    // `start` is a cmd built-in; its first quoted argument is a window title, hence the "".
    command = "cmd";
    args = ["/c", "start", "", url];
  }
  try {
    const child = spawn(command, args, { stdio: "ignore", detached: true });
    child.on("error", () => {});
    child.unref();
  } catch {
    // No browser launcher (a server without a desktop): the address is printed anyway.
  }
}

/** Start `ssh -N -L 8000:…` to the VPS and wait until its backend answers here. Returns the ssh
 * process; throws (after stopping it) when the tunnel doesn't come up. */
async function startTunnel({ target, key }) {
  if ((await statusOf(`${TUNNEL_URL}/health`, 2)) !== 0) {
    throw new Error(`something on this computer already uses port 8000 (a local backend or another tunnel?). Stop it first.`);
  }
  // Fixed arguments plus the validated target and key; no shell. ExitOnForwardFailure stops it
  // instead of running half-connected; keep-alives notice a dropped network.
  const ssh = spawn("ssh", ["-N", "-i", key, "-o", "IdentitiesOnly=yes", "-o", "ExitOnForwardFailure=yes",
    "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3",
    "-L", "127.0.0.1:8000:127.0.0.1:8000", target], { stdio: ["ignore", "ignore", "pipe"] });
  let stderr = "";
  let exited = false;
  ssh.stderr.on("data", (chunk) => { stderr += chunk; });
  ssh.on("error", () => { exited = true; });
  ssh.on("exit", () => { exited = true; });
  for (let second = 0; second < TUNNEL_SECONDS && !exited; second += 1) {
    if ((await statusOf(`${TUNNEL_URL}/health`, 2)) === 200) return ssh;
    await sleep(1000);
  }
  if (!exited) ssh.kill();
  let detail = "";
  if (stderr.trim()) detail = ` ssh said: ${stderr.trim().split("\n").pop()}`;
  throw new Error(`the SSH tunnel to ${target} didn't come up.${detail}`);
}

/** Why the backend can't be reached over HTTPS, in words a person can act on. */
function unreachableMessage(remoteUrl, problem, keyPath) {
  if (problem === "certificate") {
    let message = `your network is intercepting HTTPS to ${remoteUrl}: it answered with a certificate that isn't the backend's ` +
      "(an office or campus firewall, an antivirus or a VPN inspecting traffic). Try another network (a phone hotspot), turn on " +
      "a VPN such as Cloudflare WARP, or ask the network's admin to allow this address.";
    if (keyPath) message += ` If you have SSH access to the VPS, put its key at ${keyPath} (or set MULA_VPS_KEY) and run this again.`;
    return message;
  }
  return "the backend didn't answer. Check your internet connection, or ask whoever runs it whether it's up.";
}

async function frontendReady() {
  // Ready when the page loads and the proxy reaches the backend: a signed-out /api/auth/me is the
  // backend's 401 (502/503 would mean the backend isn't reachable).
  return (await statusOf(`${APP_URL}/`, 30)) === 200 && (await statusOf(`${APP_URL}/api/auth/me`, 30)) === 401;
}

function sleep(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  if (options.help) {
    console.log("Run the frontend against the shared Mula backend. Options: --no-open. Env: MULA_REMOTE_URL.");
    return 0;
  }
  const remoteUrl = checkRemoteUrl(process.env.MULA_REMOTE_URL || DEFAULT_REMOTE_URL);
  const major = Number(process.versions.node.split(".")[0]);
  if (major < MIN_NODE_MAJOR) throw new Error(`Node.js ${process.versions.node} is too old; install Node.js ${MIN_NODE_MAJOR} or newer from https://nodejs.org`);

  console.log(`Checking the Mula backend at ${remoteUrl}…`);
  const health = await probe(`${remoteUrl}/health`);
  // The address the frontend's proxy uses: the HTTPS backend, or the SSH tunnel to it.
  let backendUrl = remoteUrl;
  let tunnel = null;
  if (health.status !== 200) {
    const fallback = tunnelTarget(process.env, remoteUrl);
    let keyPath = null;
    if (fallback !== null) keyPath = fallback.key;
    if (health.status !== 0 || fallback === null || !existsSync(fallback.key)) {
      if (health.status !== 0) throw new Error(`the backend answered ${health.status} instead of 200. Ask whoever runs it whether it's up.`);
      throw new Error(unreachableMessage(remoteUrl, health.problem, keyPath));
    }
    if (health.problem === "certificate") console.log("Your network intercepts HTTPS to the backend; connecting through SSH instead…");
    else console.log("The backend didn't answer over HTTPS; trying SSH instead…");
    tunnel = await startTunnel(fallback);
    backendUrl = TUNNEL_URL;
    console.log(`Connected to ${fallback.target} through SSH.`);
  }

  if (!existsSync(nextBin)) {
    console.log("Installing the frontend (first run only; this takes a minute)…");
    await installFrontend();
  }
  if ((await statusOf(`${APP_URL}/`, 2)) !== 0) {
    if (tunnel !== null) tunnel.kill();
    throw new Error(`something already serves ${APP_URL} (another launcher?). Stop it first.`);
  }

  mkdirSync(logDir, { recursive: true });
  const logPath = join(logDir, "client.log");
  const log = createWriteStream(logPath);
  console.log("Starting the frontend…");
  // LARAS_BACKEND_URL is where the frontend's proxy sends /api calls (common/services/server-proxy.ts).
  // Set only for this process, so no file in the repo changes.
  const child = spawn(process.execPath, [nextBin, "dev", "--hostname", "127.0.0.1", "--port", "3000"], {
    // MULA_LOCAL_CONNECT: this web app runs on this computer, so it may start Mula Connect here
    // ("Connect this computer", features/connect/server/local-helper.ts).
    cwd: projectDir, env: { ...process.env, LARAS_BACKEND_URL: backendUrl, MULA_LOCAL_CONNECT: "true" }, stdio: ["ignore", "pipe", "pipe"],
  });
  child.stdout.pipe(log);
  child.stderr.pipe(log);
  let exited = false;
  child.on("exit", () => { exited = true; });
  // The tunnel dropping (network change, VPS restart) leaves the frontend with no backend: stop too.
  if (tunnel !== null) tunnel.on("exit", () => { console.error("run-remote: the SSH tunnel closed."); stop(); });
  function stop() {
    if (!exited) child.kill();
    if (tunnel !== null && tunnel.exitCode === null) tunnel.kill();
    console.log("\nMula stopped.");
    process.exit(0);
  }
  process.on("SIGINT", stop);
  process.on("SIGTERM", stop);

  let ready = false;
  for (let second = 0; second < READY_SECONDS && !exited; second += 1) {
    if (await frontendReady()) { ready = true; break; }
    await sleep(1000);
  }
  if (!ready) {
    if (!exited) child.kill();
    if (tunnel !== null) tunnel.kill();
    throw new Error(`the frontend didn't start. See ${logPath}`);
  }

  let via = "";
  if (tunnel !== null) via = ", through SSH";
  console.log(`\nMula is ready: ${APP_URL} (backend: ${remoteUrl}${via})`);
  console.log("New here? Choose Create account; you'll need an invite code from whoever runs this Mula.");
  console.log("Press Ctrl+C to stop.");
  if (options.open) openBrowser(APP_URL);

  if (!exited) await new Promise((resolve) => child.on("exit", resolve));
  if (tunnel !== null) tunnel.kill();
  throw new Error(`the frontend stopped. See ${logPath}`);
}

// Run only when started directly, so tests can import the helpers above.
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().then((code) => process.exit(code ?? 0)).catch((error) => {
    console.error(`run-remote: ${error.message}`);
    process.exit(1);
  });
}
