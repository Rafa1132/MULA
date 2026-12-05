import { proxyBackend } from "@/common/services/server-proxy";
import { AGENT_NAME } from "@/features/agent-builder/services/draft";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ agent: string; folder: string }> };

// A stage folder's name, by the server's rule (validator.py STAGE): 01-collect, 02_review.
const STAGE_FOLDER = /^\d{2}[-_][a-z0-9][a-z0-9_-]*$/;

// Saves one stage of a saved agent (the dashboard's stage cards). No project.
export async function PUT(request: Request, context: Context) {
  const { agent, folder } = await context.params;
  if (!AGENT_NAME.test(agent) || !STAGE_FOLDER.test(folder)) {
    return Response.json({ detail: "That stage isn't in this agent." }, { status: 404 });
  }
  return proxyBackend(request, `/api/inventory/agents/${agent}/stages/${folder}`);
}
