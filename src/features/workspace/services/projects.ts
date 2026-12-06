// The workspace page's calls: the account's projects. These are account-level (no project header).

export type Project = {
  id: string;
  name: string | null;
  // The name, or "Untitled project" until the owner names it.
  display_name: string;
  // One line about the business, set when the project is created (by hand or from a proposal).
  description: string | null;
  // owner made it; editor and member are teammates it was shared with (features/workspaces/members.py).
  role: "owner" | "editor" | "member";
  created_at: string;
};

export type Workspace = { id: string; name: string | null; projects: Project[]; max_projects: number };

async function readJson<T>(response: Response, fallback: string): Promise<T> {
  if (response.ok) return response.json();
  let detail = fallback;
  try {
    const failure = await response.json();
    if (typeof failure.detail === "string") detail = failure.detail;
  } catch {
    // Not JSON (a proxy error page); the fallback says what failed.
  }
  const error = new Error(detail);
  (error as Error & { status?: number }).status = response.status;
  throw error;
}

export async function fetchWorkspace() {
  return readJson<Workspace>(await fetch("/api/workspace", { cache: "no-store" }), "Could not load your workspace.");
}

export async function createProject(name: string) {
  const response = await fetch("/api/projects", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }),
  });
  return readJson<Project>(response, "Could not create the project.");
}

export async function renameProject(id: string, name: string) {
  const response = await fetch(`/api/projects/${id}`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }),
  });
  return readJson<Project>(response, "Could not rename the project.");
}

export async function fetchProjects() {
  return readJson<Project[]>(await fetch("/api/projects", { cache: "no-store" }), "Could not load your projects.");
}

// An agent saved in the account's inventory: an ICM workspace, ready to add to any project
// (server/src/features/icm/library.py). `version` goes up each time it is saved again. A "draft" has parts
// left for later and can't be added to a project yet; older servers omit `status`.
export type SavedAgent = {
  name: string; version: number; description: string; created_at: string; updated_at: string; status?: "draft" | "ready";
};

export async function fetchAgents() {
  const result = await readJson<{ workspaces?: unknown }>(await fetch("/api/inventory/mine", { cache: "no-store" }), "Could not load your agents.");
  if (!Array.isArray(result.workspaces)) throw new Error("The server sent an agent list Mula can't read.");
  return result.workspaces as SavedAgent[];
}
