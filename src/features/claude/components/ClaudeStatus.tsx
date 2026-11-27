"use client";

import type { PermissionMode } from "../types";
import { MODES } from "../services/claude";
import "../claude.css";

type Props = {
  mode: PermissionMode;
  onMode: (mode: PermissionMode) => void;
  disabled: boolean;
  folder: string;
  isPrivate: boolean;
  model: string;
};

/** Above the composer: where Claude works, which model answered last, and how it treats edits and commands. */
export default function ClaudeStatus({ mode, onMode, disabled, folder, isPrivate, model }: Props) {
  let where = folder;
  if (isPrivate) where = "this project's private folder";
  return <div className="claude-status">
    <span className="claude-status-item" title={folder}>Working in {where}</span>
    {model && <span className="claude-status-item">Model: {model}</span>}
    <label className="claude-status-item">
      <span>Edits and commands:</span>
      <select value={mode} disabled={disabled} onChange={(event) => onMode(event.target.value as PermissionMode)}>
        {MODES.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
    </label>
  </div>;
}
