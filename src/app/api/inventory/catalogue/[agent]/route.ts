import { proxyBackend } from "@/common/services/server-proxy";
import { AGENT_NAME } from "@/features/landing/services/catalogue-add";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ agent: string }> };

// Adds a Catalogue agent to the signed-in account's own inventory. No project: the Catalogue is outside one.
export async function POST(request: Request, context: Context) {
  const { agent } = await context.params;
  if (!AGENT_NAME.test(agent)) return Response.json({ detail: "That agent isn't in the Catalogue." }, { status: 404 });
  return proxyBackend(request, `/api/inventory/catalogue/${agent}`);
}
