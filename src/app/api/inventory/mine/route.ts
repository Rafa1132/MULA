import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

// The signed-in account's own saved agents, for the Workspace page (no project needed). Read only.
export async function GET(request: Request) {
  return proxyBackend(request, "/api/inventory/mine");
}
