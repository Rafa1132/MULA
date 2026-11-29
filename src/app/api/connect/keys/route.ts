import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

/** Your Mula Connect device keys (never the keys themselves), and making one (shown once). */
export async function GET(request: Request) {
  return proxyBackend(request, "/api/connect/keys");
}

export async function POST(request: Request) {
  return proxyBackend(request, "/api/connect/keys");
}
