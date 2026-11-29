import { connectThisComputer, isLocalRequest, localStatus } from "@/features/connect/server/local-helper";
export const dynamic = "force-dynamic";
export const runtime = "nodejs";

// "Connect this computer" (features/connect/server/local-helper.ts). Only this computer's own browser
// tab, signed in, may use it; a hosted copy of the web app reports it unavailable.

function refused() {
  return Response.json({ detail: "Only Mula on this computer can do that." }, { status: 403 });
}

export async function GET(request: Request) {
  if (!isLocalRequest(request)) return refused();
  return Response.json(await localStatus(request.headers.get("cookie") || "", process.cwd()));
}

/** Starts Mula Connect. Body: { onlyIfSaved?: boolean } (true: reconnect with a saved key, never make one). */
export async function POST(request: Request) {
  if (!isLocalRequest(request)) return refused();
  let onlyIfSaved = false;
  try {
    const body = await request.json();
    if (body?.onlyIfSaved === true) onlyIfSaved = true;
  } catch {
    // No body: a plain "Connect this computer".
  }
  try {
    return Response.json(await connectThisComputer(request.headers.get("cookie") || "", process.cwd(), onlyIfSaved));
  } catch (error) {
    let detail = "Mula couldn't connect this computer.";
    if (error instanceof Error) detail = error.message;
    return Response.json({ detail }, { status: 409 });
  }
}
