import { proxyBackend } from "@/common/services/server-proxy";
export const dynamic = "force-dynamic";

// The owner's personal workspace inventory.
export async function GET(request: Request) {
  return proxyBackend(request, "/api/inventory/workspaces");
}

// Owner only: upload a workspace .zip. `?add=true` also adds it to this project; nothing else is passed on.
export async function POST(request: Request) {
  let path = "/api/inventory/workspaces";
  if (new URL(request.url).searchParams.get("add") === "true") path += "?add=true";
  return proxyBackend(request, path);
}
