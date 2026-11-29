import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

/** Whether this project runs Claude on each sender's own computer, and the owner's switch. */
export async function GET(request: Request) {
  return proxyBackend(request, "/api/project/connect");
}

export async function PATCH(request: Request) {
  return proxyBackend(request, "/api/project/connect");
}
