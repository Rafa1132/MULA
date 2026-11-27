import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";
// Each CLI backend's status (installed, logged in, needs setup, error) and whether the kill switch is on.
export async function GET(request: Request) {
  return proxyBackend(request, "/api/cli/backends");
}
