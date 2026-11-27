import { proxyRun } from "./proxy";
import type { RunContext } from "./proxy";
export const dynamic = "force-dynamic";
// A run's status, final message, artifacts and run folder.
export async function GET(request: Request, context: RunContext) {
  return proxyRun(request, context);
}
