// Runs the Mula web app (the Next.js standalone server built by scripts/build-web.mjs) inside the
// desktop app, on this computer only (127.0.0.1), pointed at the Mula backend.
//
// It runs in an Electron utility process: a Node.js child started by Electron itself. That avoids
// running the Electron binary as plain Node (ELECTRON_RUN_AS_NODE), which the packaged app turns off
// (the runAsNode fuse in package.json) so nobody can use Mula's signed binary to run arbitrary scripts.
import { utilityProcess } from "electron";
import { createWriteStream, mkdirSync } from "node:fs";
import net from "node:net";
import { dirname, join } from "node:path";

// A fixed port keeps the web app's address the same between launches, so what the pages keep in the
// browser storage (per address, port included) survives a restart. Chosen away from 3000 and 8000,
// which run.sh, run-remote.sh and Docker use, so the desktop app can run beside them.
export const PREFERRED_PORT = 37210;
const READY_SECONDS = 60;

/** True when nothing on this computer listens on the port. */
function portFree(port) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once("error", () => resolve(false));
    server.once("listening", () => server.close(() => resolve(true)));
    server.listen(port, "127.0.0.1");
  });
}

/** A port the system says is free right now. */
function anyFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
  });
}

/** PREFERRED_PORT, or another free port when something else already uses it. */
export async function choosePort() {
  if (await portFree(PREFERRED_PORT)) return PREFERRED_PORT;
  return anyFreePort();
}

/** Start the web server. Its output goes to logPath; returns the utility process. */
export function startWebServer({ webDir, port, backendUrl, logPath }) {
  mkdirSync(dirname(logPath), { recursive: true });
  const log = createWriteStream(logPath, { flags: "a" });
  const env = {
    ...process.env,
    NODE_ENV: "production",
    // Read by the standalone server.js: listen on this computer only.
    HOSTNAME: "127.0.0.1",
    PORT: String(port),
    // Where the web app's proxy sends /api calls (src/common/services/server-proxy.ts).
    LARAS_BACKEND_URL: backendUrl,
  };
  // Mula Connect is not bundled yet, so the web app must not try to start it from a repo checkout
  // that isn't there (src/features/connect/server/local-helper.ts). Turned on when the helper ships.
  delete env.MULA_LOCAL_CONNECT;
  const child = utilityProcess.fork(join(webDir, "server.js"), [], {
    cwd: webDir,
    env,
    stdio: "pipe",
    serviceName: "Mula web app",
  });
  child.stdout?.pipe(log);
  child.stderr?.pipe(log);
  return child;
}

/** Status code of a GET, or 0 when nothing answers in time. */
async function statusOf(url, seconds) {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(seconds * 1000), redirect: "manual" });
    await response.body?.cancel();
    return response.status;
  } catch {
    return 0;
  }
}

function sleep(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

/** Wait until the page loads and the proxy reaches the backend: a signed-out /api/auth/me is the
 * backend's 401 (502/503 would mean the backend isn't reachable). Same test as run-remote.mjs.
 * Throws when the server stops or isn't ready in time. */
export async function waitUntilReady(appOrigin, child, logPath) {
  let exited = false;
  child.once("exit", () => { exited = true; });
  for (let second = 0; second < READY_SECONDS && !exited; second += 1) {
    const page = await statusOf(`${appOrigin}/`, 10);
    if (page === 200 && (await statusOf(`${appOrigin}/api/auth/me`, 10)) === 401) return;
    await sleep(1000);
  }
  if (exited) throw new Error(`The web app stopped while starting. Its log is at ${logPath}`);
  throw new Error(`The web app didn't start within ${READY_SECONDS} seconds. Its log is at ${logPath}`);
}

/** Status code of the backend's /health, or 0 when it doesn't answer. */
export async function backendHealth(backendUrl) {
  return statusOf(`${backendUrl}/health`, 10);
}
