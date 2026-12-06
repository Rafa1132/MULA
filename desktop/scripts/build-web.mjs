// Build the web app for the desktop app: `next build` in the repository root with MULA_STANDALONE=1
// (see next.config.ts), then gather the standalone server, its static files and public/ into
// desktop/build/web, which electron-builder puts inside the app.
//
// Next.js copies every file the server code might read into the standalone folder. This script then
// refuses any file that must never ship inside an app given to other people: env files, the backend,
// local state (.runtime holds Mula Connect keys) and key files. If one appears, the build fails
// instead of packaging it.
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, readdirSync, rmSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

const desktopDir = join(dirname(fileURLToPath(import.meta.url)), "..");
const repoDir = join(desktopDir, "..");
const nextBin = join(repoDir, "node_modules", "next", "dist", "bin", "next");
const standaloneDir = join(repoDir, ".next", "standalone");
const outDir = join(desktopDir, "build", "web");

/** A path inside the build that must not ship, or null when it is fine. */
export function forbiddenReason(relativePath) {
  const parts = relativePath.split(sep);
  const name = parts[parts.length - 1];
  if (name.startsWith(".env")) return "an env file (secrets)";
  if (parts[0] === "server") return "the backend's source";
  if (parts[0] === ".runtime") return "local state (Mula Connect keys, logs)";
  if (parts[0] === "desktop") return "the desktop app's own folder";
  if (name.endsWith(".key") || name.endsWith(".pem")) return "a key file";
  return null;
}

function listFiles(dir) {
  const files = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) files.push(...listFiles(path));
    else files.push(path);
  }
  return files;
}

function main() {
  if (!existsSync(nextBin)) {
    throw new Error("The web app's packages aren't installed. In the repository root, run: npm ci");
  }
  console.log("Building the web app (standalone)…");
  const build = spawnSync(process.execPath, [nextBin, "build"], {
    cwd: repoDir,
    env: { ...process.env, MULA_STANDALONE: "1" },
    stdio: "inherit",
  });
  if (build.status !== 0) throw new Error(`next build failed (exit ${build.status}).`);
  if (!existsSync(join(standaloneDir, "server.js"))) {
    throw new Error(`next build didn't write ${join(standaloneDir, "server.js")}. Is output: "standalone" set?`);
  }

  rmSync(outDir, { recursive: true, force: true });
  cpSync(standaloneDir, outDir, { recursive: true });
  // Next.js copies server/scripts/mula_connect.py because local-helper.ts names that path. The desktop
  // app never runs it from there (it unsets MULA_LOCAL_CONNECT), so the backend's folder is removed.
  // This is the only thing removed on purpose; anything else forbidden below fails the build.
  const backendCopy = join(outDir, "server");
  if (existsSync(backendCopy)) {
    rmSync(backendCopy, { recursive: true, force: true });
    console.log("Removed server/ from the web build (backend source the desktop app doesn't run).");
  }
  // The standalone server doesn't include the browser's files; Next.js expects them beside it.
  cpSync(join(repoDir, ".next", "static"), join(outDir, ".next", "static"), { recursive: true });
  cpSync(join(repoDir, "public"), join(outDir, "public"), { recursive: true });

  const problems = [];
  for (const file of listFiles(outDir)) {
    const path = relative(outDir, file);
    const reason = forbiddenReason(path);
    if (reason !== null) problems.push(`${path}: ${reason}`);
  }
  if (problems.length > 0) {
    rmSync(outDir, { recursive: true, force: true });
    throw new Error(`The build contains files that must not ship; nothing was kept:\n  ${problems.join("\n  ")}`);
  }
  console.log(`Web app ready in ${relative(repoDir, outDir)}`);
}

// Run only when started directly, so tests can import forbiddenReason.
if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  try {
    main();
  } catch (error) {
    console.error(`build-web: ${error.message}`);
    process.exit(1);
  }
}
