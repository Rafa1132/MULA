import { proxyBackend } from "@/common/services/server-proxy";
import { CHAT_ID } from "@/features/chats/services/chats";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ chat: string }> };

/** Teammates' turns in this chat as they happen (NDJSON); the stream ends when the page leaves. */
export async function GET(request: Request, context: Context) {
  const { chat } = await context.params;
  if (!CHAT_ID.test(chat)) return Response.json({ detail: "That chat wasn't found." }, { status: 404 });
  return proxyBackend(request, `/api/chats/${chat}/watch`);
}
