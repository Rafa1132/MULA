// Mula Desktop: the Electron main process. It checks the Mula backend, starts the web app on this
// computer (web-server.mjs) and shows it in a window. The window is an ordinary web page: no Node.js,
// no access to files, only the web app's own address. Local file work belongs to Mula Connect, not
// to this window.
import { app, BrowserWindow, session, shell } from "electron";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  DEFAULT_REMOTE_URL, checkRemoteUrl, isAppUrl, isExternalWebUrl, permissionAllowed, statusPageUrl,
} from "./rules.mjs";
import { backendHealth, choosePort, startWebServer, waitUntilReady } from "./web-server.mjs";

const here = dirname(fileURLToPath(import.meta.url));

let mainWindow = null;
let webServer = null;
// The web app's address once it runs, e.g. http://127.0.0.1:37210. Until then no page is the app's.
let appOrigin = null;
// Set when Mula is quitting, so the web server stopping then isn't reported as a failure.
let quitting = false;

/** Where the built web app is: inside the app bundle when packaged, desktop/build/web when run with
 * `npm start` from the repository. */
function webDirectory() {
  if (app.isPackaged) return join(process.resourcesPath, "web");
  return join(here, "..", "build", "web");
}

function logPath() {
  return join(app.getPath("logs"), "web.log");
}

function showStatus(message, isError) {
  if (mainWindow === null || mainWindow.isDestroyed()) return;
  mainWindow.loadURL(statusPageUrl(message, isError)).catch(() => {});
}

/** The window may only show the web app. A link elsewhere opens in the person's own browser; anything
 * that isn't an ordinary web address (file:, custom schemes) is never opened. */
function guardNavigation(contents) {
  contents.on("will-navigate", (event, url) => {
    if (isAppUrl(url, appOrigin)) return;
    event.preventDefault();
    if (isExternalWebUrl(url)) shell.openExternal(url).catch(() => {});
  });
  contents.setWindowOpenHandler(({ url }) => {
    if (isExternalWebUrl(url)) shell.openExternal(url).catch(() => {});
    return { action: "deny" };
  });
  contents.on("will-attach-webview", (event) => event.preventDefault());
}

/** Only the web app's own pages get permissions, and only the microphone and the clipboard. */
function guardPermissions() {
  session.defaultSession.setPermissionRequestHandler((contents, permission, callback, details) => {
    const requestingUrl = details.requestingUrl || contents.getURL();
    callback(permissionAllowed(permission, requestingUrl, appOrigin, details.mediaTypes || []));
  });
  session.defaultSession.setPermissionCheckHandler((_contents, permission, requestingOrigin, details) => {
    let mediaTypes = [];
    if (details.mediaType) mediaTypes = [details.mediaType];
    return permissionAllowed(permission, requestingOrigin, appOrigin, mediaTypes);
  });
}

function createWindow() {
  const window = new BrowserWindow({
    width: 1280,
    height: 840,
    minWidth: 900,
    minHeight: 600,
    title: "Mula",
    show: false,
    webPreferences: {
      // The page is web content: no Node.js, isolated from Electron's own code, and sandboxed.
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
    },
  });
  guardNavigation(window.webContents);
  window.once("ready-to-show", () => window.show());
  window.on("closed", () => { mainWindow = null; });
  return window;
}

async function startMula() {
  mainWindow = createWindow();
  showStatus("Checking the Mula server…", false);
  try {
    const backendUrl = checkRemoteUrl(process.env.MULA_REMOTE_URL || DEFAULT_REMOTE_URL);
    const health = await backendHealth(backendUrl);
    if (health === 0) {
      throw new Error(`The Mula server at ${backendUrl} didn't answer. Check your internet connection, `
        + "or ask whoever runs it whether it's up.");
    }
    if (health !== 200) {
      throw new Error(`The Mula server at ${backendUrl} answered ${health} instead of 200. Ask whoever runs it whether it's up.`);
    }
    const webDir = webDirectory();
    if (!existsSync(join(webDir, "server.js"))) {
      throw new Error(`The web app isn't built (${webDir}). In desktop/, run: npm run build:web`);
    }
    showStatus("Starting Mula…", false);
    const port = await choosePort();
    appOrigin = `http://127.0.0.1:${port}`;
    webServer = startWebServer({ webDir, port, backendUrl, logPath: logPath() });
    webServer.once("exit", (code) => {
      webServer = null;
      if (!quitting) showStatus(`The web app stopped (exit ${code}). Its log is at ${logPath()}`, true);
    });
    await waitUntilReady(appOrigin, webServer, logPath());
    await mainWindow.loadURL(`${appOrigin}/`);
  } catch (error) {
    showStatus(error.message, true);
  }
}

function stopWebServer() {
  if (webServer !== null) {
    webServer.kill();
    webServer = null;
  }
}

// One Mula at a time: opening it again brings the running window forward instead of starting a
// second web server.
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow === null) return;
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  });
  app.on("before-quit", () => {
    quitting = true;
    stopWebServer();
  });
  // Closing the window quits Mula, on macOS too: the web server only exists for the window.
  app.on("window-all-closed", () => app.quit());
  app.whenReady().then(() => {
    guardPermissions();
    startMula();
  });
}
