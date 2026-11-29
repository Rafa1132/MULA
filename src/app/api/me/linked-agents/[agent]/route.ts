import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ agent: string }> };
// Only the agents Mula links; anything else never reaches the backend.
const AGENT = /^(claude|codex)$/;

function unknown() {
  return Response.json({ detail: "Mula links Claude and ChatGPT." }, { status: 404 });
}

/** Add: links the login your Mula Connect helper reports for this agent. */
export async function POST(request: Request, context: Context) {
  const { agent } = await context.params;
  if (!AGENT.test(agent)) return unknown();
  return proxyBackend(request, `/api/me/linked-agents/${agent}`);
}

/** Remove the link. */
export async function DELETE(request: Request, context: Context) {
  const { agent } = await context.params;
  if (!AGENT.test(agent)) return unknown();
  return proxyBackend(request, `/api/me/linked-agents/${agent}`);
}
