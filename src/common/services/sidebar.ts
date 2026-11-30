// Hiding the project sidebar (common/components/Sidebar.tsx): the keyboard shortcut, the drag rule,
// and remembering the choice in this browser. Kept apart from the component so it can be tested.

const STORAGE_KEY = "mula.sidebar.hidden";
// How far the edge must be dragged before the sidebar hides or comes back; a shorter drag is a slip.
export const DRAG_DISTANCE = 60;

type Shortcut = { key: string; metaKey: boolean; ctrlKey: boolean; altKey: boolean; shiftKey: boolean; target: EventTarget | null };

/** ⌘B on a Mac, Ctrl+B elsewhere. Not while typing in a rich-text field, where B means bold. */
export function isToggleShortcut(event: Shortcut) {
  if (event.key.toLowerCase() !== "b") return false;
  if (event.altKey || event.shiftKey) return false;
  if (!event.metaKey && !event.ctrlKey) return false;
  const target = event.target as { isContentEditable?: boolean } | null;
  if (target?.isContentEditable === true) return false;
  return true;
}

/** Whether a drag of `moved` pixels (positive is to the right) should flip the sidebar. */
export function shouldToggleAfterDrag(hidden: boolean, moved: number) {
  if (hidden) return moved >= DRAG_DISTANCE;
  return moved <= -DRAG_DISTANCE;
}

/** Storage can be blocked (private windows, previews); then the sidebar simply starts shown. */
export function readSidebarHidden() {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

export function saveSidebarHidden(hidden: boolean) {
  try {
    window.localStorage.setItem(STORAGE_KEY, String(hidden));
  } catch {
    // Not remembered; it still hides for this page.
  }
}
