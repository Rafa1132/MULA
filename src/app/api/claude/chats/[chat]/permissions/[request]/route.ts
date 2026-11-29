import { proxyBackend } from "@/common/services/server-proxy";
import { CHAT_ID } from "@/features/chats/services/chats";
import { REQUEST_ID } from "@/features/claude/services/claude";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ chat: string; request: string }> };

// The owner's Allow / Deny for an edit or command Claude Code asked to run.
export async function POST(request: Request, context: Context) {
  const { chat, request: requestId } = await context.params;
  if (!CHAT_ID.test(chat)) return Response.json({ detail: "That chat wasn't found." }, { status: 404 });
  if (!REQUEST_ID.test(requestId)) return Response.json({ detail: "That request isn't waiting any more." }, { status: 409 });
  return proxyBackend(request, `/api/claude/chats/${chat}/permissions/${requestId}`);
}
