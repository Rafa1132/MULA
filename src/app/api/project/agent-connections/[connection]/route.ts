import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

const CONNECTION_ID = /^[0-9a-f-]{36}$/;

/** Disconnects one coding agent: its key stops working at once. */
export async function DELETE(request: Request, context: { params: Promise<{ connection: string }> }) {
  const { connection } = await context.params;
  if (!CONNECTION_ID.test(connection)) return Response.json({ detail: "That connection wasn't found." }, { status: 404 });
  return proxyBackend(request, `/api/project/agent-connections/${connection}`);
}
