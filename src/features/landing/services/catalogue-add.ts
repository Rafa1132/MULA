// Adding a Catalogue agent to the signed-in account's inventory (server: features/icm/routes.py,
// POST /api/inventory/catalogue/{name}), and where to go afterwards.

// The same rule the server uses for an agent's folder name (features/icm/validator.py NAME).
export const AGENT_NAME = /^[a-z0-9][a-z0-9-]{0,63}$/;

export const OLD_SERVER = "This Mula server can't add Catalogue agents yet. It needs updating to the latest version.";

export type AddedAgent ={ name: string; version: number; description: string };

/** The Workspace page's Agents section, naming the agent just added so it can say so. */
export function myAgentsHref(name: string) {
  return `/workspace?added=${encodeURIComponent(name)}#agents`;
}

/** The agent named in a My agents link, or "" when there is none or it isn't a valid name. */
export function addedAgentFrom(search: string) {
  const name = new URLSearchParams(search).get("added") ?? "";
  if (!AGENT_NAME.test(name)) return "";
  return name;
}

export async function addCatalogueAgent(name: string): Promise<AddedAgent> {
  if (!AGENT_NAME.test(name)) throw new Error("That agent isn't in the Catalogue.");
  const response = await fetch(`/api/inventory/catalogue/${name}`, { method: "POST", cache: "no-store" });
  if (response.status === 401) throw new Error("Your session has ended. Log in again to add this agent.");
  if (!response.ok) {
    let detail = "The agent couldn't be added. Please try again.";
    try {
      const failure = await response.json();
      if (typeof failure.detail === "string") detail = failure.detail;
      if (failure.detail && typeof failure.detail.message === "string") detail = failure.detail.message;
      // FastAPI's own 404 for a route it doesn't have: the Mula server is older than this page.
      if (response.status === 404 && failure.detail === "Not Found") detail = OLD_SERVER;
    } catch {
      // Not JSON (a proxy error page); the fallback says what failed.
    }
    throw new Error(detail);
  }
  return response.json();
}
