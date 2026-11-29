// Workspaces (server/src/features/icm): one workspace is one ICM workflow. A chat with it either runs
// it (one chat, one run) or builds/edits it with Mula's harness.

export type IssueCounts = { errors: number; warnings: number };

export type Issue = { level: "error" | "warning"; path: string; check: string; message: string };

export type StageStatus = { stage: string; complete: boolean; files: string[] };

// A Draft has validator errors (a new one has no stages yet); a Ready workspace has none.
export type WorkspaceStatus = "draft" | "ready";

export type ChatKind = "run" | "build";

export type WorkspaceSummary = {
  name: string;
  description: string;
  stages: string[];
  issues: IssueCounts;
  status: WorkspaceStatus;
  // Run chats only.
  chats: number;
  // The version saved in the viewer's inventory under the same name, or null.
  inventory_version: number | null;
};

export type WorkspaceList = {
  workspaces: WorkspaceSummary[];
  role: string;
  template: boolean;
  folder: { path: string; private: boolean };
};

export type WorkspaceChat = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  kind: ChatKind;
  run_path: string | null;
  stages: StageStatus[];
};

export type WorkspaceDetail = {
  name: string;
  description: string;
  stages: string[];
  issues: Issue[];
  status: WorkspaceStatus;
  chats: WorkspaceChat[];
  builds: WorkspaceChat[];
  role: string;
  inventory_version: number | null;
};

export type WorkspaceRun = {
  workspace: string;
  kind: ChatKind;
  run_path: string | null;
  stages: StageStatus[];
  status: WorkspaceStatus;
  role: string;
};

export type InventoryWorkspace = { name: string; version: number; description: string; created_at: string; updated_at: string };
