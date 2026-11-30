import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

/** Settings → Coding agents → Connect on the hosted site: a one-time code and the command to paste
 * (server: connect/setup_codes.py). */
export async function POST(request: Request) {
  return proxyBackend(request, "/api/me/setup-codes");
}
