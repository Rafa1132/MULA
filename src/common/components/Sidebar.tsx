"use client";

import { useEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import Icon from "./Icon";
import ProjectSwitcher from "./ProjectSwitcher";
import { useProjectId } from "../hooks/useProjectId";
import { projectPath } from "../services/project";
import { isToggleShortcut, readSidebarHidden, saveSidebarHidden, shouldToggleAfterDrag } from "../services/sidebar";

// "inbox" and "apps" stay accepted so their (now unlisted) pages still render with a sidebar.
type Section = "workspace" | "workspaces" | "team" | "board" | "inbox" | "catalogue" | "apps" | "inventory" | "memory";

type Props = {
  // "workspace" is the project's chat, kept under its old name so callers don't change.
  // "workspaces" is the ICM workspaces page (features/workspaces), shown to people as Agents.
  active: Section;
  username: string;
  onSignOut: () => void;
  busy?: boolean;
};

type Item = { section: Section; path: string; icon: "home" | "agent" | "team" | "board" | "catalogue" | "tool" | "memory"; label: string };

// Inbox is gone from the list and My apps is hidden for now; their pages still open by address.
const ITEMS: Item[] = [
  // /chats opens the Chats page; a project that runs the single-conversation chat is sent on to it.
  { section: "workspace", path: "/chats", icon: "home", label: "Chat" },
  // Inside a project, workspaces are called Agents. The address stays /workspaces so links keep working.
  { section: "workspaces", path: "/workspaces", icon: "agent", label: "Agents" },
  { section: "team", path: "/team", icon: "team", label: "Team" },
  { section: "board", path: "/board", icon: "board", label: "Board" },
  { section: "catalogue", path: "/catalogue", icon: "catalogue", label: "Catalogue" },
  { section: "inventory", path: "/inventory", icon: "tool", label: "Inventory" },
  { section: "memory", path: "/memory", icon: "memory", label: "Memory" },
];

/**
 * The project page's left side: the project switcher, the project's sections, and the account.
 * It hides with ⌘B / Ctrl+B or by dragging its right edge to the left, and comes back the same ways
 * (or with the button at the top left). The choice is remembered in this browser (services/sidebar.ts).
 */
export default function Sidebar({ active, username, onSignOut, busy = false }: Props) {
  const projectId = useProjectId();
  const [hidden, setHidden] = useState(false);
  const dragStart = useRef<number | null>(null);

  useEffect(() => {
    setHidden(readSidebarHidden());
  }, []);

  function changeHidden(next: boolean) {
    setHidden(next);
    saveSidebarHidden(next);
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (!isToggleShortcut(event)) return;
      event.preventDefault();
      setHidden((current) => {
        saveSidebarHidden(!current);
        return !current;
      });
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  function startDrag(event: ReactPointerEvent<HTMLElement>) {
    dragStart.current = event.clientX;
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function endDrag(event: ReactPointerEvent<HTMLElement>) {
    if (dragStart.current === null) return;
    const moved = event.clientX - dragStart.current;
    dragStart.current = null;
    if (shouldToggleAfterDrag(hidden, moved)) changeHidden(!hidden);
  }

  let section = "";
  const current = ITEMS.find((item) => item.section === active);
  if (current) section = current.path;
  let toggleLabel = "Hide sidebar (⌘B)";
  if (hidden) toggleLabel = "Show sidebar (⌘B)";
  if (hidden) {
    return <>
      <aside className="sidebar sidebar-hidden" data-hidden="true" aria-label="Project sidebar (hidden)" />
      <div className="sidebar-reveal" onPointerDown={startDrag} onPointerUp={endDrag} aria-hidden="true" />
      <button type="button" className="icon-button sidebar-show" aria-label={toggleLabel} title={toggleLabel} onClick={() => changeHidden(false)}>
        <Icon name="chevron" />
      </button>
    </>;
  }
  return (
      <aside className="sidebar">
        <ProjectSwitcher section={section} />
        <nav aria-label="Project">
          {ITEMS.map((item) => {
            let className = "nav-item";
            let ariaCurrent: "page" | undefined;
            if (item.section === active) {
              className += " active-nav";
              ariaCurrent = "page";
            }
            return <a key={item.section} className={className} href={projectPath(projectId, item.path)} aria-current={ariaCurrent}><Icon name={item.icon} />{item.label}</a>;
          })}
        </nav>
        <div className="sidebar-bottom">
          <span className="avatar">{username.slice(0, 1).toUpperCase()}</span>
          <strong>{username}</strong>
          <button className="icon-button signout" aria-label="Sign out" onClick={onSignOut} disabled={busy}><Icon name="exit" /></button>
        </div>
        <div className="sidebar-handle" role="separator" aria-orientation="vertical" aria-label="Drag left to hide the sidebar"
          title={toggleLabel} onPointerDown={startDrag} onPointerUp={endDrag} />
      </aside>
  );
}
