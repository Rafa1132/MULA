/** The parts of a Catalogue entry a saved agent's card needs to find its picture. */
export type ArtSource = { type: string; agentTemplate?: string; image: string; imageAlt: string };

export type AgentArt = { src: string; alt: string };

/**
 * A saved agent's picture: the artwork of the Catalogue agent it was added from. The Catalogue saves an
 * agent under its template's folder name (`add_from_catalogue` in server/src/features/icm/library.py), so
 * the saved name is the match. An agent made in the agent builder, or renamed since, has no artwork, and
 * the empty `src` makes the card show the agent's initial instead (CatalogueImage's fallback tile).
 */
export function artworkFor(name: string, entries: ArtSource[]): AgentArt {
  const entry = entries.find((candidate) => candidate.type === "agent" && candidate.agentTemplate === name);
  if (entry === undefined) return { src: "", alt: "" };
  return { src: entry.image, alt: entry.imageAlt };
}
