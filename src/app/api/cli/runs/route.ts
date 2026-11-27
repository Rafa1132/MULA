import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";
// Start one CLI run (one task in, one result out).
export async function POST(request: Request) {
  return proxyBackend(request, "/api/cli/runs");
}
