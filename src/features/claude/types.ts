// What the Claude Code chat sends and saves (server/src/features/claude_code). A reply is an ordered
// list of blocks, so a reloaded chat shows the same text, tool activity and decisions as the live one.

export type PermissionState = "pending" | "allowed" | "denied" | "expired";

export type TextBlock = { type: "text"; text: string };
export type ToolBlock = {
  type: "tool";
  id: string;
  name: string;
  summary: string;
  input: string;
  result: { content: string; is_error: boolean } | null;
  permission: PermissionState | null;
  // Only while the prompt is waiting: the id the owner's answer is sent with.
  request_id?: string;
};
export type CompactBlock = { type: "compact"; trigger: string; before: number | null; after: number | null };
export type ResetBlock = { type: "reset" };
export type ResultBlock = { type: "result"; cost: number | null; turns: number | null; denied_tools: string[] };
export type ChatBlock = TextBlock | ToolBlock | CompactBlock | ResetBlock | ResultBlock;

// manual: ask the owner for every edit or command. acceptEdits: allow file edits. plan: only plan.
export type PermissionMode = "manual" | "acceptEdits" | "plan";

export type FolderView = { path: string; private: boolean; role?: string };

export type ModelOption = { value: string; name: string; description: string };
