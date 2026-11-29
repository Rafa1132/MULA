import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

/** Your coding agent (Claude, ChatGPT, Local or OpenRouter) and which ones you can use in this project. */
export async function GET(request: Request) {
  return proxyBackend(request, "/api/project/coding-agent");
}

export async function PUT(request: Request) {
  return proxyBackend(request, "/api/project/coding-agent");
}
