import { proxyBackend } from "@/common/services/server-proxy";
import { WORKSPACE_NAME } from "@/features/workspaces/services/workspaces";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ workspace: string }> };

// One workspace: its stages, problems, status, run chats and build chats.
export async function GET(request: Request, context: Context) {
  const { workspace } = await context.params;
  if (!WORKSPACE_NAME.test(workspace)) return Response.json({ detail: "That workspace wasn't found." }, { status: 404 });
  return proxyBackend(request, `/api/workspaces/${workspace}`);
}
