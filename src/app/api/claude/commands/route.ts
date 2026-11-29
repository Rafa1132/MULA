import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";
// The `/` menu: Claude Code's commands for this project's folder, its models and permission mode.
export async function GET(request: Request) {
  return proxyBackend(request, "/api/claude/commands");
}
