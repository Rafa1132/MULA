import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ account: string }> };
// Account ids are uuid4 text; anything else never reaches the backend.
const ACCOUNT_ID = /^[0-9a-f-]{36}$/;

async function forward(request: Request, context: Context) {
  const { account } = await context.params;
  if (!ACCOUNT_ID.test(account)) return Response.json({ detail: "That teammate isn't on this project." }, { status: 404 });
  return proxyBackend(request, `/api/project/members/${account}`);
}

/** Change a teammate's role (owner only). */
export async function PATCH(request: Request, context: Context) {
  return forward(request, context);
}

/** Remove a teammate (owner), or leave the project (yourself). */
export async function DELETE(request: Request, context: Context) {
  return forward(request, context);
}
