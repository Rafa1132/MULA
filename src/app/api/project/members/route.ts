import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

/** The project's teammates (anyone on the project) and adding one by username (owner only). */
export async function GET(request: Request) {
  return proxyBackend(request, "/api/project/members");
}

export async function POST(request: Request) {
  return proxyBackend(request, "/api/project/members");
}
