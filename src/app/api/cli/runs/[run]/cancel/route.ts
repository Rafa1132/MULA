import { proxyRun } from "../proxy";
import type { RunContext } from "../proxy";
export const dynamic = "force-dynamic";
// Stops the run and everything it started.
export async function POST(request: Request, context: RunContext) {
  return proxyRun(request, context, "/cancel");
}
