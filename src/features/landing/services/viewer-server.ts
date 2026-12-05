import { cookies } from "next/headers";
import { backendUrl } from "@/common/services/server-proxy";
import type { Viewer } from "./account";

// The session cookie the server sets at sign-in (server/src/features/auth/service.py COOKIE).
const SESSION_COOKIE = "mula_session";
// A slow backend should not hold up the page: past this, the browser checks instead.
const TIMEOUT_MS = 1500;

/**
 * Who is viewing, worked out while the page is rendered on the server, so the top bar is drawn
 * with the right button (Log in or the profile) from the first paint instead of popping in after
 * a check in the browser.
 *
 * No session cookie means signed out, with no backend call. With one, the backend says whose it is.
 * If the backend cannot answer, this returns "checking" and the browser checks as before.
 * Server components only: it reads the request's cookies.
 */
export async function getViewer(): Promise<Viewer> {
  const store = await cookies();
  const session = store.get(SESSION_COOKIE);
  if (session === undefined || session.value === "") return { state: "signed-out" };
  try {
    const response = await fetch(`${backendUrl()}/api/auth/me`, {
      // Only the session cookie is passed on, never logged.
      headers: { Cookie: `${SESSION_COOKIE}=${session.value}` },
      cache: "no-store",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.status === 401) return { state: "signed-out" };
    if (!response.ok) return { state: "checking" };
    const account = await response.json();
    if (typeof account.username !== "string") return { state: "checking" };
    return { state: "signed-in", username: account.username };
  } catch {
    // Unreachable or too slow: leave it to the browser's own check.
    return { state: "checking" };
  }
}
