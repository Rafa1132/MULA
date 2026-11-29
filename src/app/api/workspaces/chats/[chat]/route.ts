import { proxyBackend } from "@/common/services/server-proxy";
import { CHAT_ID } from "@/features/chats/services/chats";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ chat: string }> };

// A workspace chat: which stages are done (the workspace's, or the harness's for a build chat) and
// whether the workspace is a Draft or Ready.
export async function GET(request: Request, context: Context) {
  const { chat } = await context.params;
  if (!CHAT_ID.test(chat)) return Response.json({ detail: "That chat wasn't found." }, { status: 404 });
  return proxyBackend(request, `/api/workspaces/chats/${chat}`);
}
