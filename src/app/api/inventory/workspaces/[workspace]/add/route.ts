import { proxyBackend } from "@/common/services/server-proxy";
import { WORKSPACE_NAME } from "@/features/workspaces/services/workspaces";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ workspace: string }> };

// Owner only: copy an inventory workspace into this project (never over one already there).
export async function POST(request: Request, context: Context) {
  const { workspace } = await context.params;
  if (!WORKSPACE_NAME.test(workspace)) return Response.json({ detail: "That workspace isn't in your inventory." }, { status: 404 });
  return proxyBackend(request, `/api/inventory/workspaces/${workspace}/add`);
}
