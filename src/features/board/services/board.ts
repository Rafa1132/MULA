// Calls to /api/board. Every call carries the page's project (projectFetch); the server checks the
// account may open it and only ever opens that project's board.
import type { Board, CardDetails, CardDraft, Column } from "../types.ts";
import { projectFetch } from "../../../common/services/project.ts";
import { assigneeFromKey } from "./columns.ts";

// Card ids, for example t_3f9c0a1b2d4e5f60. Checked here so a bad id never builds a URL.
export const CARD_ID = /^t_[0-9a-f]{8,32}$/;

const FALLBACK = "The Board couldn't do that. Please try again.";

/** The server's own message when it sent one, else a readable fallback. */
export async function readError(response: Response): Promise<string> {
  if (response.status === 401) return "Your session expired. Sign in again.";
  try {
    const body = await response.json();
    if (typeof body.detail === "string" && body.detail !== "Not Found") return body.detail;
  } catch {
    // A proxy may answer with HTML; keep the fallback.
  }
  return FALLBACK;
}

async function request(path: string, init: RequestInit = {}) {
  const response = await projectFetch(path, { cache: "no-store", ...init });
  if (!response.ok) throw new Error(await readError(response));
  return response;
}

function cardPath(cardId: string, action = "") {
  if (!CARD_ID.test(cardId)) throw new Error("That card isn't on this board.");
  return `/api/board/cards/${cardId}${action}`;
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export async function loadBoard(signal?: AbortSignal): Promise<Board> {
  return (await request("/api/board", { signal })).json();
}

export async function loadCard(cardId: string, signal?: AbortSignal): Promise<CardDetails> {
  return (await request(cardPath(cardId), { signal })).json();
}

/** The API body for a new or edited card: trimmed text, and the chosen assignee (null for nobody). */
export function cleanDraft(draft: CardDraft) {
  const body: { title: string; notes: string; assignee: { kind: "member" | "agent"; id: string } | null; column?: Column } = {
    title: draft.title.trim(),
    notes: draft.notes.trim(),
    assignee: assigneeFromKey(draft.assignee),
  };
  if (draft.column !== undefined) body.column = draft.column;
  return body;
}

export async function addCard(draft: CardDraft): Promise<CardDetails> {
  return (await request("/api/board/cards", json("POST", cleanDraft(draft)))).json();
}

export async function changeCard(cardId: string, draft: CardDraft): Promise<CardDetails> {
  return (await request(cardPath(cardId), json("PATCH", cleanDraft(draft)))).json();
}

/** Move a card to another column. Only tracks where it stands; nothing runs. */
export async function moveCard(cardId: string, column: Column): Promise<CardDetails> {
  return (await request(cardPath(cardId), json("PATCH", { column }))).json();
}

export async function addComment(cardId: string, text: string): Promise<CardDetails> {
  return (await request(cardPath(cardId, "/comments"), json("POST", { text: text.trim() }))).json();
}

export async function archiveCard(cardId: string): Promise<void> {
  await request(cardPath(cardId, "/archive"), { method: "POST" });
}
