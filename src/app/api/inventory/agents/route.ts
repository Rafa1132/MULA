import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

// Saves a new agent from the agent builder (/agents/new) into the signed-in account's inventory. No project.
export async function POST(request: Request) {
  return proxyBackend(request, "/api/inventory/agents");
}
