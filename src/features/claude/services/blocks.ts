// Builds a Claude Code reply's blocks from its events as they stream in. The server does the same
// when it saves a reply (server/src/features/claude_code/blocks.py); both are tested against the same
// event sequences, so a reloaded chat looks like the live one.
import type { ChatEvent } from "../../operator/services/stream.ts";
import type { ChatBlock, ToolBlock } from "../types.ts";

export const MAX_BLOCKS = 400;

// Events that belong in a Claude Code reply; everything else (session, memory, done) is not a block.
const BLOCK_EVENTS = new Set(["token", "tool_use", "tool_result", "permission_request", "permission_answered", "compact", "reset", "result"]);

export function isBlockEvent(type: string) {
  return BLOCK_EVENTS.has(type);
}

function add(blocks: ChatBlock[], block: ChatBlock): ChatBlock[] {
  if (blocks.length >= MAX_BLOCKS) return blocks;
  return [...blocks, block];
}

function updateTool(blocks: ChatBlock[], match: (block: ToolBlock) => boolean, change: (block: ToolBlock) => ToolBlock): ChatBlock[] {
  let found = false;
  const next = [...blocks];
  // The newest matching tool wins, as on the server.
  for (let index = next.length - 1; index >= 0; index--) {
    const block = next[index];
    if (block.type === "tool" && match(block)) {
      next[index] = change(block);
      found = true;
      break;
    }
  }
  if (!found) return blocks;
  return next;
}

/** The blocks after one more event. Never changes the array it is given. */
export function applyEvent(blocks: ChatBlock[], event: ChatEvent): ChatBlock[] {
  if (event.type === "token" && typeof event.content === "string") {
    const last = blocks[blocks.length - 1];
    if (last && last.type === "text") return [...blocks.slice(0, -1), { type: "text", text: last.text + event.content }];
    return add(blocks, { type: "text", text: event.content });
  }
  if (event.type === "tool_use") {
    return add(blocks, { type: "tool", id: event.id ?? "", name: event.name ?? "", summary: event.summary ?? "", input: event.input ?? "", result: null, permission: null });
  }
  if (event.type === "tool_result") {
    const result = { content: event.content ?? "", is_error: event.is_error === true };
    return updateTool(blocks, (block) => block.id === event.tool_use_id, (block) => ({ ...block, result }));
  }
  if (event.type === "permission_request") {
    const known = blocks.some((block) => block.type === "tool" && block.id === event.tool_use_id);
    let withTool = blocks;
    if (!known) {
      // The prompt arrived without its tool row: show it as its own row.
      withTool = add(blocks, { type: "tool", id: event.tool_use_id ?? "", name: event.tool ?? "", summary: event.summary ?? "", input: event.input ?? "", result: null, permission: null });
    }
    return updateTool(withTool, (block) => block.id === event.tool_use_id, (block) => ({ ...block, permission: "pending", request_id: event.request_id }));
  }
  if (event.type === "permission_answered") {
    let permission: ToolBlock["permission"] = "denied";
    if (event.expired) permission = "expired";
    else if (event.allow) permission = "allowed";
    return updateTool(blocks, (block) => block.request_id === event.request_id, (block) => ({ ...block, permission }));
  }
  if (event.type === "compact") {
    return add(blocks, { type: "compact", trigger: event.trigger ?? "", before: event.before ?? null, after: event.after ?? null });
  }
  if (event.type === "reset") return add(blocks, { type: "reset" });
  if (event.type === "result") {
    return add(blocks, { type: "result", turns: event.turns ?? null, tokens: event.tokens ?? null, denied_tools: event.denied_tools ?? [] });
  }
  return blocks;
}

/** The reply's plain text (its text blocks), for "Play reply" and the saved message text. */
export function blocksText(blocks: ChatBlock[]): string {
  return blocks.filter((block) => block.type === "text").map((block) => (block as { text: string }).text).join("");
}

const TOOL_PERMISSIONS = new Set(["pending", "allowed", "denied", "expired"]);

/** Saved blocks from the server, checked: anything unexpected is dropped rather than rendered. */
export function normalizeSaved(value: unknown): ChatBlock[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const found: ChatBlock[] = [];
  for (const item of value) {
    if (!item || typeof item !== "object") continue;
    const block = item as Record<string, unknown>;
    if (block.type === "text" && typeof block.text === "string") found.push({ type: "text", text: block.text });
    if (block.type === "tool" && typeof block.name === "string") {
      let result: ToolBlock["result"] = null;
      const saved = block.result as Record<string, unknown> | null;
      if (saved && typeof saved.content === "string") result = { content: saved.content, is_error: saved.is_error === true };
      let permission: ToolBlock["permission"] = null;
      if (typeof block.permission === "string" && TOOL_PERMISSIONS.has(block.permission)) permission = block.permission as ToolBlock["permission"];
      found.push({ type: "tool", id: String(block.id ?? ""), name: block.name, summary: String(block.summary ?? ""), input: String(block.input ?? ""), result, permission });
    }
    if (block.type === "compact") found.push({ type: "compact", trigger: String(block.trigger ?? ""), before: numberOrNull(block.before), after: numberOrNull(block.after) });
    if (block.type === "reset") found.push({ type: "reset" });
    if (block.type === "result") {
      const denied = Array.isArray(block.denied_tools) ? block.denied_tools.filter((tool) => typeof tool === "string") : [];
      // Replies saved before tokens were shown carry a cost instead; it is ignored, not displayed.
      found.push({ type: "result", turns: numberOrNull(block.turns), tokens: tokensOrNull(block.tokens), denied_tools: denied as string[] });
    }
  }
  return found;
}

function tokensOrNull(value: unknown): { input: number; output: number } | null {
  if (!value || typeof value !== "object") return null;
  const tokens = value as Record<string, unknown>;
  const input = numberOrNull(tokens.input);
  const output = numberOrNull(tokens.output);
  if (input === null || output === null) return null;
  return { input, output };
}

function numberOrNull(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  return null;
}

/** The words for a tool row's state. */
export function toolState(block: ToolBlock): string {
  if (block.permission === "pending") return "Waiting for your OK";
  if (block.permission === "denied") return "Denied";
  if (block.permission === "expired") return "Not answered";
  if (block.result && block.result.is_error) return "Failed";
  if (block.result) return "Done";
  return "Running";
}

/** Token counts as people read them: 850, 1.2k, 24k. */
export function tokensLabel(count: number | null): string {
  if (count === null) return "?";
  if (count >= 10_000) return `${Math.round(count / 1000)}k`;
  if (count >= 1000) return `${(count / 1000).toFixed(1)}k`;
  return String(count);
}

/**
 * The end-of-reply line: how many turns it took (only when it took several) and the tokens it used.
 * There is no price: replies come out of a subscription, and the CLI's cost is a session total anyway.
 * "" when there is nothing to say (a command that never reached the model).
 */
export function resultLine(block: { turns: number | null; tokens: { input: number; output: number } | null }): string {
  const parts: string[] = [];
  if (block.turns !== null && block.turns > 1) parts.push(`${block.turns} turns`);
  if (block.tokens && (block.tokens.input > 0 || block.tokens.output > 0)) {
    parts.push(`${tokensLabel(block.tokens.input)} tokens read · ${tokensLabel(block.tokens.output)} written`);
  }
  return parts.join(" · ");
}

/** A model's name as people know it ("Opus 5.5") from the id Claude Code reports ("claude-opus-5-5"). Unknown ids are shown as they are. */
export function modelLabel(model: string, models: { value: string; name: string; resolved: string }[]): string {
  if (!model) return "";
  // "default" resolves to whichever model is the default, so it can't name a model on its own.
  const known = models.find((entry) => entry.resolved === model && entry.value !== "default");
  if (known) return known.name;
  return model;
}

/** The model a `/model <x>` command switched to, read from its answer ("Set model to Sonnet 5.5 for this session only"). "" if it isn't one. */
export function modelFromCommandResult(text: string): string {
  const plain = text.replace(/[`*]/g, "").trim();
  const match = /^Set model to\s+(.+?)(?:\s+for this session only)?\.?$/i.exec(plain);
  if (!match) return "";
  return match[1].trim();
}
