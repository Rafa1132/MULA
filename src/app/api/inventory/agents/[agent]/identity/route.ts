import { proxyBackend } from "@/common/services/server-proxy";
import { AGENT_NAME } from "@/features/agent-builder/services/draft";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ agent: string }> };

// Renames a saved agent and changes its description (the configuration page's Agent fields). No project.
export async function PUT(request: Request, context: Context) {
  const { agent } = await context.params;
  if (!AGENT_NAME.test(agent)) return Response.json({ detail: "That workspace isn't in your inventory." }, { status: 404 });
  return proxyBackend(request, `/api/inventory/agents/${agent}/identity`);
}
