import { proxyBackend } from "@/common/services/server-proxy";
import { WORKSPACE_NAME } from "@/features/workspaces/services/workspaces";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ workspace: string }> };

// The workspace's folder as a .zip (never any run's work).
export async function GET(request: Request, context: Context) {
  const { workspace } = await context.params;
  if (!WORKSPACE_NAME.test(workspace)) return Response.json({ detail: "That workspace wasn't found." }, { status: 404 });
  return proxyBackend(request, `/api/workspaces/${workspace}/download`);
}
