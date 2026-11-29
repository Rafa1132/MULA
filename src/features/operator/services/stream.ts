// A question one agent asked another; the owner approves it unless it was approved in advance.
export type AgentRequest = {
  id: string;
  from_agent: string;
  to_agent: string;
  to_name: string;
  question: string;
  status: "pending" | "running" | "answered" | "declined" | "failed" | "expired";
  answer: string | null;
  message_id: number | null;
  approved_in_advance: boolean;
  // The A2A task state derived from status (server/src/features/a2a/tasks.py), e.g. "auth-required".
  state?: string;
};

export type ChatEvent = {
  type: "session" | "token" | "done" | "error" | "attachment" | "memory" | "request"
    // Claude Code chat mode (features/claude, server/src/features/claude_code/protocol.py):
    | "init" | "commands" | "tool_use" | "tool_result" | "permission_request" | "permission_answered" | "compact" | "reset" | "result"
    // A model other than Claude answers: the OpenRouter coding agent (server/src/features/connect/openrouter.py).
    | "answered_by";
  session_id?: string;
  // The chat a message was saved in (the Chats page); a draft chat learns its id from this.
  chat_id?: string;
  content?: string;
  detail?: string;
  note?: string;
  paths?: string[];
  truncated?: boolean;
  request?: AgentRequest;
  // Claude Code events. Which fields are set depends on `type`.
  id?: string;
  name?: string;
  summary?: string;
  input?: string;
  tool?: string;
  tool_use_id?: string;
  request_id?: string;
  is_error?: boolean;
  allow?: boolean;
  expired?: boolean;
  trigger?: string;
  subtype?: string;
  before?: number | null;
  after?: number | null;
  conversation_id?: string;
  tokens?: { input: number; output: number };
  // A result's text (a slash command's answer, such as the one from /model).
  text?: string;
  turns?: number | null;
  denied_tools?: string[];
  model?: string;
  permission_mode?: string;
  commands?: { name: string; description: string; argument_hint: string; builtin: boolean; available?: boolean }[];
};

export async function readChatStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: ChatEvent) => void,
) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  let finished = false;

  function processLine(line: string) {
    if (!line.trim()) return;
    const event: ChatEvent = JSON.parse(line);
    if (event.type === "error") {
      throw new Error(
        event.detail || "The reply could not be completed. Try again.",
      );
    }
    if (event.type === "done") finished = true;
    onEvent(event);
  }

  try {
    while (!finished) {
      const result = await reader.read();
      if (result.done) break;
      // A network chunk can split a JSON line or even a multibyte character.
      pending += decoder.decode(result.value, { stream: true });
      let newline = pending.indexOf("\n");
      while (newline !== -1) {
        processLine(pending.slice(0, newline));
        pending = pending.slice(newline + 1);
        newline = pending.indexOf("\n");
      }
    }
    pending += decoder.decode();
    if (pending.trim()) processLine(pending);
    if (!finished) {
      throw new Error(
        "The connection ended before the reply finished. Please try again.",
      );
    }
  } finally {
    // Cancel also propagates Stop and interrupted reads through the proxy.
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
