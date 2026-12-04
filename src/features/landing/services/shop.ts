import { CATALOGUE_ENTRIES } from "@/features/catalogue";

// Agents every workspace already has, so there is nothing to add: not listed in the shop.
const BUILT_IN_AGENTS = ["operator"];

// The public Catalogue lists agents only for now, minus the built-in ones. The shop grid and the
// product pages both read this, so an entry has a page exactly when it is in the grid; anything
// else (apps, plugins, the Operator) gets a 404.
export const SHOP_ENTRIES = CATALOGUE_ENTRIES.filter((entry) => entry.type === "agent" && !BUILT_IN_AGENTS.includes(entry.id));

/** The listed entry with this id, or undefined. */
export function findShopEntry(id: string) {
  return SHOP_ENTRIES.find((entry) => entry.id === id);
}
