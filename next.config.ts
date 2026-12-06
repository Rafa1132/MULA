import type { NextConfig } from "next";

const config: NextConfig = {
  // Keep the repository's existing AGENTS.md as the source of coding standards.
  agentRules: false,
};

// The desktop app (desktop/) runs the web app from one self-contained folder, so it needs no npm
// install on the user's computer: `next build` with MULA_STANDALONE=1 writes that folder to
// .next/standalone. Docker, run.sh and run-remote.sh don't set it and keep using `next start` / `next dev`.
if (process.env.MULA_STANDALONE === "1") {
  // What lands in that folder is checked by desktop/scripts/build-web.mjs, not filtered here:
  // outputFileTracingExcludes also drops the built app's own server chunks under Turbopack.
  config.output = "standalone";
}

export default config;
