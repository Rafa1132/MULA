import { proxyBackend } from "@/common/services/server-proxy";
// The project's Board: its columns, cards, and the teammates and agents a card can be for.
export async function GET(request: Request) {
  return proxyBackend(request, "/api/board");
}
