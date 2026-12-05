import { proxyBackend } from "@/common/services/server-proxy";
import { AGENT_NAME } from "@/features/agent-builder/services/draft";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ agent: string }> };

// Replaces one existing text file of a saved agent (the dashboard's file editor). No project.
export async function PUT(request: Request, context: Context) {
  const { agent } = await context.params;
  if (!AGENT_NAME.test(agent)) return Response.json({ detail: "That workspace isn't in your inventory." }, { status: 404 });
  return proxyBackend(request, `/api/inventory/agents/${agent}/file`);
}
