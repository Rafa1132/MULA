import { proxyRun } from "../proxy";
import type { RunContext } from "../proxy";
export const dynamic = "force-dynamic";
// The run's live output as one JSON event per line. Closing the page stops reading, not the run.
export async function GET(request: Request, context: RunContext) {
  return proxyRun(request, context, "/events");
}
