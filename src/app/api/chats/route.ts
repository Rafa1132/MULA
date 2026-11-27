import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";
// The project's chats (newest activity first) and which chat mode the server runs.
export async function GET(request: Request) {
  return proxyBackend(request, "/api/chats");
}
