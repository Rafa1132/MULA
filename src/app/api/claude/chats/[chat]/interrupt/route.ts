import { proxyBackend } from "@/common/services/server-proxy";
import { CHAT_ID } from "@/features/chats/services/chats";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ chat: string }> };

// Stops the chat's current reply (like Esc in Claude Code); the chat and its session stay.
export async function POST(request: Request, context: Context) {
  const { chat } = await context.params;
  if (!CHAT_ID.test(chat)) return Response.json({ detail: "That chat wasn't found." }, { status: 404 });
  return proxyBackend(request, `/api/claude/chats/${chat}/interrupt`);
}
