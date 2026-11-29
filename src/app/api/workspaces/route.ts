import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

// The project's workspaces (features/icm): one ICM workflow each, Draft or Ready.
export async function GET(request: Request) {
  return proxyBackend(request, "/api/workspaces");
}

// Owner only: a new Draft workspace `{name, description}`; its build chat fills in the stages.
export async function POST(request: Request) {
  return proxyBackend(request, "/api/workspaces");
}
