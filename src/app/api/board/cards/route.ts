import { proxyBackend } from "@/common/services/server-proxy";
// Add a card, in To do unless another column is named. The Board only tracks work; nothing runs.
export async function POST(request: Request) {
  return proxyBackend(request, "/api/board/cards");
}
