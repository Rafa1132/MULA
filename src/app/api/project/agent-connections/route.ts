import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

/** This project's coding-agent connections (the workspace MCP server), and making a new one. */
export async function GET(request: Request) {
  return proxyBackend(request, "/api/project/agent-connections");
}

export async function POST(request: Request) {
  return proxyBackend(request, "/api/project/agent-connections");
}
