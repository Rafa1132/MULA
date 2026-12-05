import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

// The agent builder's Review step: the validator's findings for the agent as written. Saves nothing.
export async function POST(request: Request) {
  return proxyBackend(request, "/api/inventory/agents/check");
}
