import { proxyBackend } from "@/common/services/server-proxy";
import { CHAT_ID } from "@/features/chats/services/chats";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ chat: string }> };

/** One chat with its messages. Chat ids are 32 hex characters; anything else never reaches the backend. */
export async function GET(request: Request, context: Context) {
  const { chat } = await context.params;
  if (!CHAT_ID.test(chat)) return Response.json({ detail: "That chat wasn't found." }, { status: 404 });
  return proxyBackend(request, `/api/chats/${chat}`);
}
