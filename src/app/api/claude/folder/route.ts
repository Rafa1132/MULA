import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";
// The folder this project's chats work in: private by default, or one the owner chose (owner only to change).
export async function GET(request: Request) {
  return proxyBackend(request, "/api/claude/folder");
}
export async function PUT(request: Request) {
  return proxyBackend(request, "/api/claude/folder");
}
