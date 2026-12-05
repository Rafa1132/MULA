import { proxyBackend } from "@/common/services/server-proxy";
import { AGENT_NAME } from "@/features/agent-builder/services/draft";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ agent: string }> };

// Saves a saved agent's stages in a new order, with stages added, removed or changed. No project.
export async function PUT(request: Request, context: Context) {
  const { agent } = await context.params;
  if (!AGENT_NAME.test(agent)) return Response.json({ detail: "That agent isn't in your agents." }, { status: 404 });
  return proxyBackend(request, `/api/inventory/agents/${agent}/stages`);
}
