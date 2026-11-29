import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";
// Owner only: add AGENTS.md, CLAUDE.md and Agent Builder to a folder the owner chose (private folders get them automatically).
export async function POST(request: Request) {
  return proxyBackend(request, "/api/icm/template");
}
