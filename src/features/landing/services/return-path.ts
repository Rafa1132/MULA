// Where to go after logging in or registering: `?next=` on /login and /register. It comes from the
// address bar, so anyone can write one; only a path on this site is followed, never another site.

const MAX_LENGTH = 512;
// A stand-in origin for parsing: a path that resolves anywhere else was trying to leave the site.
const HERE = "https://mula.invalid";

/** `raw` as a path on this site (path, query and hash), or "" when it isn't one. */
export function safeReturnPath(raw: string | null) {
  if (!raw || raw.length > MAX_LENGTH) return "";
  // "//evil.com" and "/\evil.com" are read by browsers as other sites; control characters can hide that.
  if (!raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return "";
  if (/[\u0000-\u001f\u007f\\]/.test(raw)) return "";
  let url: URL;
  try {
    url = new URL(raw, HERE);
  } catch {
    return "";
  }
  if (url.origin !== HERE) return "";
  return `${url.pathname}${url.search}${url.hash}`;
}

/** The return path named in a page's query string, or "". */
export function returnPathFrom(search: string) {
  return safeReturnPath(new URLSearchParams(search).get("next"));
}

/** A link to /login or /register that comes back to `path` afterwards. */
export function accountHref(mode: "login" | "register", path: string) {
  const base = `/${mode}`;
  const next = safeReturnPath(path);
  if (!next) return base;
  return `${base}?next=${encodeURIComponent(next)}`;
}
