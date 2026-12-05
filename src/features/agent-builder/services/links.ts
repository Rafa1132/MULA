// Where the agent pages live. Kept apart from the pages, so links to them don't load the pages themselves.
export const NEW_AGENT_HREF = "/agents/new";

/** A saved agent's dashboard. `name` is a validated folder name (lowercase letters, digits, hyphens). */
export function agentHref(name: string) {
  return `/agents/${encodeURIComponent(name)}`;
}
