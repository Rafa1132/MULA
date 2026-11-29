import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

/** Settings → Coding agents: your linked Claude and ChatGPT logins (server: connect/linking.py). */
export async function GET(request: Request) {
  return proxyBackend(request, "/api/me/linked-agents");
}
