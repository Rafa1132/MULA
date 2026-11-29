import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";
// Owner only: switch every CLI adapter off for the project (cancelling live runs) or back on.
export async function PUT(request: Request) {
  return proxyBackend(request, "/api/cli/killswitch");
}
