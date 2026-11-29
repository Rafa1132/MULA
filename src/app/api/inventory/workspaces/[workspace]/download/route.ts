import { proxyBackend } from "@/common/services/server-proxy";
import { WORKSPACE_NAME } from "@/features/workspaces/services/workspaces";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ workspace: string }> };

// An inventory workspace as a .zip.
export async function GET(request: Request, context: Context) {
  const { workspace } = await context.params;
  if (!WORKSPACE_NAME.test(workspace)) return Response.json({ detail: "That workspace isn't in your inventory." }, { status: 404 });
  return proxyBackend(request, `/api/inventory/workspaces/${workspace}/download`);
}
