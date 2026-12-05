"use client";

import { useState } from "react";
import type { CSSProperties } from "react";
import { Icon } from "@/common/components";
import type { AgentFile } from "../services/api";

type Folder = { name: string; path: string; folders: Folder[]; files: AgentFile[] };

type Props = {
  name: string;
  files: AgentFile[];
  // The file shown in the editor area, highlighted here.
  active: string;
  onOpen: (path: string) => void;
  onHide: () => void;
};

// Which ICM layer a top-level entry is, shown beside it so the tree reads as the architecture.
const LAYERS: Record<string, string> = {
  "AGENTS.md": "L0", "CLAUDE.md": "L0", "CONTEXT.md": "L1", "stages": "L2", "shared": "L3",
};

/**
 * The agent's folder as an explorer, the way a code editor shows one: folders fold open and closed,
 * files open in the editor area. In each folder its files come first, then its subfolders. Files not saved yet (a new agent, or unsaved changes) are in italics.
 */
export default function Explorer({ name, files, active, onOpen, onHide }: Props) {
  const [closed, setClosed] = useState<Set<string>>(new Set());
  const root = buildTree(files);

  function toggle(path: string) {
    setClosed((current) => {
      const next = new Set(current);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }

  function collapseAll() {
    setClosed(new Set(["", ...allFolders(root)]));
  }

  const rootOpen = !closed.has("");
  return <nav className="explorer" aria-label="Files">
    <div className="explorer-head">
      <span>Explorer</span>
      <span className="explorer-head-actions">
        <button type="button" className="explorer-icon" aria-label="Collapse folders" title="Collapse folders" onClick={collapseAll}><Icon name="collapseAll" /></button>
        <button type="button" className="explorer-icon" aria-label="Hide the explorer" title="Hide the explorer (⌘B)" onClick={onHide}>
          <span aria-hidden="true">«</span>
        </button>
      </span>
    </div>
    <button type="button" className="explorer-row explorer-root" aria-expanded={rootOpen} onClick={() => toggle("")}>
      <Chevron open={rootOpen} />
      <span className="explorer-name">{name || "new-agent"}</span>
    </button>
    {rootOpen && <Items folder={root} depth={1} closed={closed} active={active} onToggle={toggle} onOpen={onOpen} />}
  </nav>;
}

function Items({ folder, depth, closed, active, onToggle, onOpen }: {
  folder: Folder; depth: number; closed: Set<string>; active: string; onToggle: (path: string) => void; onOpen: (path: string) => void;
}) {
  return <ul className="explorer-list" role="group" style={guide(depth)}>
    {/* Files first, then folders, top to bottom. */}
    {folder.files.map((file) => {
      const base = file.path.split("/").pop() ?? file.path;
      return <li key={file.path}>
        <button type="button" className={fileClass(file.path === active, Boolean(file.preview))} style={indent(depth)}
          aria-current={currentFile(file.path === active)} onClick={() => onOpen(file.path)}>
          <span className="explorer-chevron-space" aria-hidden="true" />
          <span className="explorer-type explorer-type-file" aria-hidden="true">{fileBadge(base)}</span>
          <span className="explorer-name">{base}</span>
          {depth === 1 && LAYERS[base] && <span className="explorer-layer">{LAYERS[base]}</span>}
        </button>
      </li>;
    })}
    {folder.folders.map((child) => {
      const open = !closed.has(child.path);
      return <li key={child.path}>
        <button type="button" className="explorer-row" style={indent(depth)} aria-expanded={open} onClick={() => onToggle(child.path)}>
          <Chevron open={open} />
          <span className="explorer-type" aria-hidden="true"><Icon name="folder" /></span>
          <span className="explorer-name">{child.name}</span>
          {depth === 1 && LAYERS[child.name] && <span className="explorer-layer">{LAYERS[child.name]}</span>}
        </button>
        {open && <Items folder={child} depth={depth + 1} closed={closed} active={active} onToggle={onToggle} onOpen={onOpen} />}
      </li>;
    })}
  </ul>;
}

function Chevron({ open }: { open: boolean }) {
  let className = "explorer-chevron";
  if (!open) className = "explorer-chevron explorer-chevron-closed";
  return <span className={className} aria-hidden="true"><Icon name="chevron" /></span>;
}

/** Nested folders from the flat paths, each folder's files and subfolders sorted by name. */
export function buildTree(files: AgentFile[]): Folder {
  const root: Folder = { name: "", path: "", folders: [], files: [] };
  for (const file of files) {
    const parts = file.path.split("/");
    let folder = root;
    for (const part of parts.slice(0, -1)) {
      let child = folder.folders.find((item) => item.name === part);
      if (!child) {
        let path = part;
        if (folder.path) path = `${folder.path}/${part}`;
        child = { name: part, path, folders: [], files: [] };
        folder.folders.push(child);
      }
      folder = child;
    }
    folder.files.push(file);
  }
  sortFolder(root);
  return root;
}

function sortFolder(folder: Folder) {
  folder.folders.sort((a, b) => a.name.localeCompare(b.name));
  folder.files.sort((a, b) => a.path.localeCompare(b.path));
  folder.folders.forEach(sortFolder);
}

function allFolders(folder: Folder): string[] {
  return folder.folders.flatMap((child) => [child.path, ...allFolders(child)]);
}

/** Rows step in by depth, so the indent guides line up. */
function indent(depth: number) {
  return { paddingLeft: `${8 + depth * 12}px` };
}

/** Where a folder's indent guide runs: under the chevron of the folder row above, whose depth is one less. */
function guide(depth: number) {
  return { "--guide": `${16 + (depth - 1) * 12}px` } as CSSProperties;
}

/** A two-letter tag for a file's type, the way an editor marks files: MD, CSV, JS… */
function fileBadge(name: string) {
  const extension = name.split(".").pop() ?? "";
  if (extension === "md") return "M↓";
  return extension.slice(0, 3).toUpperCase();
}

function fileClass(active: boolean, preview: boolean) {
  const names = ["explorer-row", "explorer-file"];
  if (active) names.push("explorer-file-active");
  if (preview) names.push("explorer-file-preview");
  return names.join(" ");
}

function currentFile(active: boolean) {
  if (active) return "page" as const;
  return undefined;
}
