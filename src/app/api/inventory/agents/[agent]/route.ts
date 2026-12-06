import { proxyBackend } from "@/common/services/server-proxy";
import { AGENT_NAME } from "@/features/agent-builder/services/draft";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ agent: string }> };

const NOT_FOUND = { detail: "That workspace isn't in your inventory." };

// A saved agent's dashboard: its files and stages (GET), and saving stage changes (PUT). No project.
export async function GET(request: Request, context: Context) {
  const { agent } = await context.params;
  if (!AGENT_NAME.test(agent)) return Response.json(NOT_FOUND, { status: 404 });
  return proxyBackend(request, `/api/inventory/agents/${agent}`);
}

// Removes the agent from the account's inventory (projects keep the copies they already have).
export async function DELETE(request: Request, context: Context) {
  const { agent } = await context.params;
  if (!AGENT_NAME.test(agent)) return Response.json(NOT_FOUND, { status: 404 });
  return proxyBackend(request, `/api/inventory/agents/${agent}`);
}

export async function PUT(request: Request, context: Context) {
  const { agent } = await context.params;
  if (!AGENT_NAME.test(agent)) return Response.json(NOT_FOUND, { status: 404 });
  return proxyBackend(request, `/api/inventory/agents/${agent}`);
}
