// The configuration is split into sectors, one shown at a time, picked from the header above them.

export type Sector = "agent" | "stages" | "shared" | "deployment";

export const SECTORS: { id: Sector; label: string; tag: string }[] = [
  { id: "agent", label: "Agent", tag: "" },
  { id: "stages", label: "Stages", tag: "Layer 2" },
  { id: "shared", label: "Shared files", tag: "Layer 3" },
  // Not built yet: for now it shows Mula's check of the agent.
  { id: "deployment", label: "Deployment", tag: "Soon" },
];

/** The sector a URL hash names (`#stages`), so a sector can be linked and survives a reload; else the first. */
export function sectorFromHash(hash: string): Sector {
  const id = hash.replace(/^#/, "");
  const found = SECTORS.find((sector) => sector.id === id);
  if (found) return found.id;
  return SECTORS[0].id;
}

/** The sector an arrow key moves to from `current`, wrapping around at either end. */
export function nextSector(current: Sector, step: 1 | -1): Sector {
  const index = SECTORS.findIndex((sector) => sector.id === current);
  const next = (index + step + SECTORS.length) % SECTORS.length;
  return SECTORS[next].id;
}
