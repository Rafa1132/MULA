import { connectAgent, isAgent, isLocalRequest } from "@/features/connect/server/local-helper";
export const dynamic = "force-dynamic";
export const runtime = "nodejs";

// Settings → Coding agents → Connect on the local web app (features/connect/server/local-helper.ts):
// links this computer's Claude or ChatGPT login and adds Mula's tools to it. Only this computer's own
// browser tab, signed in, may use it.

/** Body: { agent: "claude" | "codex" }. */
export async function POST(request: Request) {
  if (!isLocalRequest(request)) return Response.json({ detail: "Only Mula on this computer can do that." }, { status: 403 });
  let agent: unknown;
  try {
    agent = (await request.json())?.agent;
  } catch {
    agent = undefined;
  }
  if (!isAgent(agent)) return Response.json({ detail: "Say which agent to connect: claude or codex." }, { status: 422 });
  try {
    return Response.json(await connectAgent(request.headers.get("cookie") || "", process.cwd(), agent));
  } catch (error) {
    let detail = "Mula couldn't connect this agent.";
    if (error instanceof Error) detail = error.message;
    return Response.json({ detail }, { status: 409 });
  }
}
