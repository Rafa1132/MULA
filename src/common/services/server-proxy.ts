import { PROJECT_HEADER, isProjectId } from "./project.ts";

// Proxy only known application endpoints; credentials stay in HttpOnly cookies.

const MAX_UPLOAD_BYTES = 5_000_000;

/** The Mula server this web app talks to: LARAS_BACKEND_URL (the VPS, via .env.local or run-remote), else this computer. */
export function backendUrl() {
  return (process.env.LARAS_BACKEND_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
}

export async function proxyBackend(request: Request, path: string) {
  if (request.method !== "GET") {
    const origin = request.headers.get("origin");
    if (origin) {
      try {
        if (new URL(origin).host !== request.headers.get("host")) {
          return Response.json({ detail: "Request origin is not allowed." }, { status: 403 });
        }
      } catch {
        return Response.json({ detail: "Request origin is not allowed." }, { status: 403 });
      }
    }
  }
  const backend = backendUrl();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Cookie: request.headers.get("cookie") || "",
  };
  // Which project the call is for (see common/services/project.ts). Only a well-formed id is
  // passed on; the server still checks that the account may open that project.
  const project = request.headers.get(PROJECT_HEADER);
  if (project !== null && isProjectId(project)) headers[PROJECT_HEADER] = project;
  const options: RequestInit = {
    method: request.method, headers, cache: "no-store", signal: request.signal,
  };
  if (request.method !== "GET" && path.startsWith("/api/inventory/workspaces") && request.body) {
    // A workspace upload: a binary .zip, passed on unchanged and bounded like the server's own limit
    // (features/icm/archive.py MAX_ZIP_BYTES). The server checks every file inside it.
    const reader = request.body.getReader();
    const chunks: Uint8Array[] = [];
    let bytes = 0;
    try {
      while (true) {
        const chunk = await reader.read();
        if (chunk.done) break;
        bytes += chunk.value.byteLength;
        if (bytes > MAX_UPLOAD_BYTES) {
          await reader.cancel();
          return Response.json({ detail: "That file is too big; agents are at most 5 MB." }, { status: 413 });
        }
        chunks.push(chunk.value);
      }
    } finally { reader.releaseLock(); }
    const body = new Uint8Array(bytes);
    let offset = 0;
    for (const chunk of chunks) { body.set(chunk, offset); offset += chunk.byteLength; }
    headers["Content-Type"] = request.headers.get("content-type") || "application/octet-stream";
    options.body = body;
  } else if (request.method !== "GET") {
    if ((path.startsWith("/api/agents/") || path.startsWith("/api/memory") || path.startsWith("/api/projects") || path.startsWith("/api/onboarding") || path.startsWith("/api/orchestrator") || path.startsWith("/api/board") || path.startsWith("/api/knowledge") || path.startsWith("/api/support") || path.startsWith("/api/channels") || path.startsWith("/api/cli") || path.startsWith("/api/claude") || path.startsWith("/api/workspaces") || path.startsWith("/api/inventory") || path.startsWith("/api/icm") || path.startsWith("/api/project/") || path.startsWith("/api/connect/")) && request.body) {
      // JSON can expand CSV characters into escapes; allow that overhead while
      // bounding the upload before buffering or forwarding it to the server.
      const reader = request.body.getReader();
      const decoder = new TextDecoder();
      let bytes = 0;
      let body = "";
      let maxBytes = 400_000;
      if (path.startsWith("/api/memory")) maxBytes = 64_000;
      // A note holds up to 20,000 characters; as UTF-8 inside JSON that can reach ~4 bytes each.
      if (path.startsWith("/api/memory/notes")) maxBytes = 200_000;
      // A project name is at most 80 characters.
      if (path.startsWith("/api/projects")) maxBytes = 4_000;
      // A teammate change is a username and a role.
      if (path.startsWith("/api/project/")) maxBytes = 4_000;
      // A device key's name (60 characters); the helper itself talks to the server directly.
      if (path.startsWith("/api/connect/")) maxBytes = 4_000;
      // Profile answers and assistant messages: at most 8,000 characters of text.
      if (path.startsWith("/api/onboarding") || path.startsWith("/api/orchestrator")) maxBytes = 40_000;
      // A card holds a 200-character title and 4,000 characters of notes; a comment 2,000.
      if (path.startsWith("/api/board")) maxBytes = 24_000;
      // A knowledge entry: a 200-character title, 4,000 characters of text and a short price.
      if (path.startsWith("/api/knowledge")) maxBytes = 24_000;
      // An inbox reply holds up to 1,500 characters; WhatsApp connection values are a few hundred.
      if (path.startsWith("/api/support") || path.startsWith("/api/channels")) maxBytes = 8_000;
      // A CLI task is at most 8,000 characters, up to ~4 bytes each as UTF-8 inside JSON.
      if (path.startsWith("/api/cli")) maxBytes = 40_000;
      // A folder path is at most 1,024 characters; an Allow / Deny answer is a few bytes.
      if (path.startsWith("/api/claude")) maxBytes = 8_000;
      // Workspace actions carry at most a name and a one-line description.
      if (path.startsWith("/api/workspaces") || path.startsWith("/api/inventory") || path.startsWith("/api/icm")) maxBytes = 8_000;
      // The agent builder sends a whole agent: every layer's text, stages and reference files.
      if (path.startsWith("/api/inventory/agents")) maxBytes = 400_000;
      try {
        while (true) {
          const chunk = await reader.read();
          if (chunk.done) break;
          bytes += chunk.value.byteLength;
          if (bytes > maxBytes) {
            await reader.cancel();
            return Response.json({ detail: "This request is too large. Shorten the content or attach a smaller CSV (up to 50 KB)." }, { status: 413 });
          }
          body += decoder.decode(chunk.value, { stream: true });
        }
        options.body = body + decoder.decode();
      } finally { reader.releaseLock(); }
    } else options.body = await request.text();
  }
  try {
    const response = await fetch(`${backend.replace(/\/$/, "")}${path}`, options);
    const forwarded = new Headers({
      "Content-Type": response.headers.get("content-type") || "application/json",
      "Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no",
    });
    for (const cookie of response.headers.getSetCookie()) forwarded.append("Set-Cookie", cookie);
    // Downloads (an agent's .zip) keep their file name.
    const disposition = response.headers.get("content-disposition");
    if (disposition) forwarded.set("Content-Disposition", disposition);
    return new Response(response.body, { status: response.status, headers: forwarded });
  } catch {
    return Response.json({ detail: "Cannot reach LARAS. Start the backend on port 8000 and try again." }, { status: 503 });
  }
}
