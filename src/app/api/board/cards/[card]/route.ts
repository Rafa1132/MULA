import { proxyCard } from "./proxy";
import type { CardContext } from "./proxy";
// One card with its comments and history; PATCH changes its title, notes, column or assignee.
export async function GET(request: Request, context: CardContext) {
  return proxyCard(request, context);
}
export async function PATCH(request: Request, context: CardContext) {
  return proxyCard(request, context);
}
