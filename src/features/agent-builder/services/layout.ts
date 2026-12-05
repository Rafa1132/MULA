// The explorer's width on the agent configuration page: dragged by its edge and remembered.

export const EXPLORER_WIDTH_KEY = "mula.agent-explorer-width";
export const EXPLORER_WIDTH = { initial: 260, min: 180, max: 560 };
// The editor area keeps at least this much room, however wide the explorer is dragged.
const EDITOR_MIN = 320;

/** A width the explorer can take in a window `viewport` pixels wide, in whole pixels. */
export function clampExplorerWidth(width: number, viewport: number): number {
  const max = Math.max(EXPLORER_WIDTH.min, Math.min(EXPLORER_WIDTH.max, viewport - EDITOR_MIN));
  if (!Number.isFinite(width)) return Math.min(EXPLORER_WIDTH.initial, max);
  return Math.round(Math.min(max, Math.max(EXPLORER_WIDTH.min, width)));
}

/** The remembered width, or the initial one when nothing (or something unreadable) was stored. */
export function restoreExplorerWidth(stored: string | null, viewport: number): number {
  let width = EXPLORER_WIDTH.initial;
  if (stored !== null && /^\d{2,4}$/.test(stored)) width = Number(stored);
  return clampExplorerWidth(width, viewport);
}
