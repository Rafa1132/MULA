import { proxyBackend } from "@/common/services/server-proxy";
import { RUN_ID } from "@/features/cli-runs/services/cliRuns";

export type RunContext = { params: Promise<{ run: string }> };

/** Proxies one run's call. Run ids are 32 hex characters; anything else never reaches the backend. */
export async function proxyRun(request: Request, context: RunContext, action = "") {
  const { run } = await context.params;
  if (!RUN_ID.test(run)) return Response.json({ detail: "That run wasn't found." }, { status: 404 });
  return proxyBackend(request, `/api/cli/runs/${run}${action}`);
}
