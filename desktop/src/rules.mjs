// The desktop app's decisions that don't need Electron: which backend to use, which addresses the
// window may open, which permissions a page gets, and the text of the status page. Kept here, free of
// Electron, so `npm test` in desktop/ can check them with plain Node.

// The shared Mula backend. The same default as scripts/run-remote.mjs (DEFAULT_REMOTE_URL): keep the
// two in step. It is repeated rather than imported because the packaged app only contains desktop/.
export const DEFAULT_REMOTE_URL = "https://43-173-36-209.sslip.io";

// What a page in the window may ask for. "media" is the microphone for voice input (audio only, see
// permissionAllowed); "clipboard-sanitized-write" is the copy buttons. Everything else is refused.
const ALLOWED_PERMISSIONS = new Set(["media", "clipboard-sanitized-write"]);

/** The backend address without a trailing slash. The web app's proxy sends sign-in cookies there, so
 * it must be HTTPS; plain HTTP only for this computer. Same rule as scripts/run-remote.mjs. */
export function checkRemoteUrl(value) {
  const url = String(value).trim().replace(/\/+$/, "");
  const https = /^https:\/\/[A-Za-z0-9.-]+(:[0-9]+)?$/.test(url);
  const local = /^http:\/\/(127\.0\.0\.1|localhost)(:[0-9]+)?$/.test(url);
  if (!https && !local) {
    throw new Error(`MULA_REMOTE_URL must be https://<host> (got '${value}').`);
  }
  return url;
}

/** The origin ("scheme://host:port") of an address, or null when it isn't a valid URL. */
function originOf(url) {
  try {
    return new URL(url).origin;
  } catch {
    return null;
  }
}

/** True when the address belongs to the web app this window runs (same origin, port included). */
export function isAppUrl(url, appOrigin) {
  return appOrigin !== null && originOf(url) === appOrigin;
}

/** True for an ordinary web address, which the window hands to the person's own browser. Anything
 * else (file:, javascript:, custom schemes) is never opened. */
export function isExternalWebUrl(url) {
  try {
    const protocol = new URL(url).protocol;
    return protocol === "https:" || protocol === "http:";
  } catch {
    return false;
  }
}

/** Whether a page may have a permission: only the app's own pages, only the allowed ones, and for
 * "media" only the microphone (no camera, no screen). */
export function permissionAllowed(permission, requestingUrl, appOrigin, mediaTypes = []) {
  if (!isAppUrl(requestingUrl, appOrigin)) return false;
  if (!ALLOWED_PERMISSIONS.has(permission)) return false;
  if (permission === "media") {
    return mediaTypes.length > 0 && mediaTypes.every((type) => type === "audio");
  }
  return true;
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/** The page shown while the app starts, or when it can't: plain HTML with no script, so it needs no
 * file on disk and can't run anything. The message is escaped, since it can contain error text. */
export function statusPageHtml(message, isError) {
  let heading = "Starting Mula…";
  if (isError) heading = "Mula couldn't start";
  let hint = "";
  if (isError) hint = "<p class=\"hint\">Fix the problem above, then quit and open Mula again.</p>";
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Mula</title>
<style>
  :root { color-scheme: light dark; }
  body { margin: 0; height: 100vh; display: grid; place-items: center;
         font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
  main { max-width: 34rem; padding: 2rem; }
  h1 { font-size: 1.25rem; margin: 0 0 .5rem; }
  p { margin: 0 0 .75rem; }
  .hint { opacity: .7; }
</style>
</head>
<body><main><h1>${escapeHtml(heading)}</h1><p>${escapeHtml(message)}</p>${hint}</main></body>
</html>`;
}

/** The status page as an address the window can load. */
export function statusPageUrl(message, isError) {
  return `data:text/html;charset=utf-8,${encodeURIComponent(statusPageHtml(message, isError))}`;
}
