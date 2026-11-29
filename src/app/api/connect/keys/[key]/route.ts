import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ key: string }> };
// Key ids are uuid4 text; anything else never reaches the backend.
const KEY_ID = /^[0-9a-f-]{36}$/;

/** Revoke a device key: the helper using it stops working at once. */
export async function DELETE(request: Request, context: Context) {
  const { key } = await context.params;
  if (!KEY_ID.test(key)) return Response.json({ detail: "This key was not found." }, { status: 404 });
  return proxyBackend(request, `/api/connect/keys/${key}`);
}
