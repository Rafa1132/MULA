# Design proposal: plug-and-play agent tools

Status: proposal, 2026-12-06. Step 1 (sections 1 to 3) is built; see "What step 1 built" at the end.

## The problem

A Mula agent is an ICM folder: instructions the AI follows. It says *what* to do, but not *what the AI needs to
do it*. The Video Editor shows the gap:

- Stage 04 writes a whole Remotion project per run and ends with a `RENDER.md` telling the owner to run
  `npm install` and `npm run render`. That needs Node.js, a ~100 MB `npm install`, and Remotion's headless
  Chrome download, every run. Nothing checks for any of it.
- The clips are on the owner's computer; when the agent runs through Mula's MCP, its files and outputs are on
  Mula's server.
- Nothing in the folder says "this agent needs Node 20", so neither Mula nor the AI can prepare for it.

The goal: **whoever gets an agent, by download or by deploying it in Mula, can run it with no installing or
setting up by hand.**

## Two ways to run an agent

| | **Local** (no Mula at all) | **Connected** (through Mula) |
|---|---|---|
| How they get it | Download the ICM folder, open it in Claude Code (or Codex) | Connect their AI to Mula's MCP, or use Mula Connect |
| Who installs tools | The AI, following the folder's own setup | Mula Connect's helper on their computer |
| Online services (Google Drive…) | Their own connector, signed in by them | Mula's MCP, one "Connect Google" in Mula |
| Needs Mula's server | Never | Yes |

Both are driven by **one declaration in the folder**, so an agent is written once and runs either way.

## 1. One declaration: `tools.json`

A new optional file at the top of the ICM folder, next to `SKILL.md`. It is data, not code: it says what the
agent needs, how to check for it, and where it comes from. Mula's validator checks its shape.

```json
{
  "version": 1,
  "tools": [
    {
      "id": "node",
      "kind": "runtime",
      "name": "Node.js",
      "version": ">=20 <25",
      "check": "node --version",
      "install": { "source": "nodejs.org", "version": "22.12.0" }
    },
    {
      "id": "remotion",
      "kind": "npm-project",
      "name": "Remotion renderer",
      "path": "tools/remotion",
      "needs": ["node"],
      "after": ["npx remotion browser ensure"]
    }
  ],
  "services": []
}
```

Three kinds of thing an agent can need:

| `kind` | What it is | Example | Where it comes from |
|---|---|---|---|
| `runtime` | A program on the computer | Node.js, Python | An allowlisted source, checksum-verified |
| `npm-project` / `python-project` | Libraries, pinned exactly | Remotion | A project folder *in the agent* with its lockfile (`package-lock.json`) |
| `service` (under `services`) | An online account | Google Drive, Sheets | The owner signs in (locally: their own connector; connected: through Mula) |

Why this shape:

- **No scripts ship inside agents.** Agents can be made and shared by anyone, so a downloaded agent must never
  carry a `setup.sh` the AI is told to run. Only Mula's fixed installer logic (or the AI following fixed,
  generated steps) installs anything, and only from allowlisted sources: `nodejs.org` with its published
  SHA-256, the npm registry with the lockfile's integrity hashes. The archive already only accepts text files
  (`.md`, `.json`, …), so a lockfile fits and an executable can't get in.
- **Pinned exactly.** `npm ci` with a lockfile installs the same versions on every computer, so the agent's
  instructions and the installed tools never drift apart.

## 2. The Video Editor, reshaped around an installed renderer

Today every run writes the whole Remotion project and installs it again. Instead:

- The agent ships **one fixed Remotion project** in `tools/remotion/` (`package.json`, `package-lock.json`,
  `src/`), whose composition reads the edit from input props instead of from generated code.
- It is installed **once** (`npm ci`, then `npx remotion browser ensure` for the headless Chrome).
- Each run writes only **data**: `spec.json` (clips, trims, captions). Stage 04 becomes "Render":

  ```
  npx remotion render src/index.ts Edit <run>/04-render/output/video.mp4 --props=<run>/03-spec/output/<slug>-spec.json --public-dir=<the clips folder>
  ```

The AI no longer writes React code per run, so a run can't break the build, and rendering starts in seconds.
The templates in `resources/remotion/` move into `tools/remotion/src/` as real files.

## 3. Local mode: the folder installs its own tools

For an owner who downloads the agent and opens it in Claude Code, with no Mula.

1. Mula generates **`setup/tools.md`** from `tools.json` when the agent is saved: for each tool, how to check
   it, and the exact install steps per system (macOS, Windows, Linux). It is plain instructions, like every
   other ICM file, so any AI that can run commands can follow it.
2. `AGENTS.md` (Layer 0) gets one routing line: *before the first stage, if `.tools/ready` is missing, follow
   `setup/tools.md`.* The existing `setup` trigger runs it on demand too.
3. The AI checks each tool. For anything missing it says what it will install, where, and how big, **asks
   once**, then installs:
   - a runtime it can't find goes into a folder the agent owns (`~/.mula/tools/node-22.12.0/`), downloaded
     from the allowlisted source and checked against its SHA-256, so no admin password and nothing system-wide;
   - an `npm-project` is installed once per computer into `~/.mula/tools/<id>-<fingerprint>/`, the
     fingerprint being a hash of the project's files: every agent with the same project shares that install,
     and a changed project gets a new folder. A `mula-installed.json` written last marks it complete.
4. It writes `.tools/ready.json` with what it found or installed and where, so later runs skip straight to work
   and stages find the tools.

Everything lives under `~/.mula/tools/`, so ten agents that need Node, or the same renderer, install it once.

**Online services in local mode** stay the owner's: `setup/tools.md` names the service and how to connect it in
their AI (for example Claude's own Google Drive connector). Mula can't sign them in without Mula.

## 4. Connected mode: one Mula MCP that holds the other tools

For an owner who connects their AI to Mula. The AI sees one MCP server, Mula's, and through it:

- **The agent's own tools** (today's `read_workspace_file`, `write_output`, …).
- **Online services**, as a gateway. Mula acts as an MCP *client* of each upstream server (or calls the service's
  API itself) and shows its tools under prefixed names (`gdrive_search`, `sheets_update`). The owner connects each
  service once in Mula; Mula keeps the tokens encrypted, refreshes them, and every agent reuses them. The agent
  key the AI already uses decides whose tokens apply.
- **Local tools, run on the owner's computer.** The VPS can't see their clips and can't render video. So a
  local tool call (`video_render`) goes to the **Mula Connect helper** on their computer, which installs tools
  from `tools.json` exactly as in local mode (same allowlist, same consent) and runs them there. The helper
  already runs work on the owner's computer; this adds a "run this tool" job beside the Claude Code turn.

Only the running agent's tools are shown. While a Video Editor run is open, the AI sees the video tools; for a
Sheets report agent, only Sheets. This keeps the list short, which keeps the AI accurate. Clients that don't
refresh their tool list mid-session get a `list_tools_for_agent` tool instead.

## 5. Where it shows in Mula

The **Deployment** sector (today a placeholder) becomes the agent's readiness page:

- **Tools**: each tool from `tools.json`, with its size, and, when connected through the helper, whether it is
  installed on this computer ("Node.js 22 ✓ · Remotion renderer: not installed, 180 MB").
- **Services**: each service with a **Connect** button, or "Connected as …".
- **Setup answers**: the questionnaire (`setup/questionnaire.md`) answered once here, written into the files
  before the first run, instead of typed in chat.
- **Mula's check**, as today.

The agent page's builder gets a way to add tools from a short list (Node, Python, Remotion, ffmpeg…), so owners
building their own agents don't write `tools.json` by hand.

## 6. Safety

- Agents carry declarations and lockfiles, never executables or scripts. The archive's text-only rule stays.
- Installs come only from an allowlist of sources, each checksum- or integrity-verified. A `tools.json` naming
  anything else fails Mula's check.
- The owner agrees once per agent, seeing what will be installed and where. Nothing installs silently, and
  nothing needs an admin password.
- Service tokens are stored encrypted, never logged, and revocable from Mula; disconnecting a service or an
  agent key stops access at once.

## 7. Plan, in order

1. **`tools.json` and local setup.** Schema and validator rule; generate `setup/tools.md`; the `AGENTS.md`
   routing line. Reshape the Video Editor around `tools/remotion/` with props and a lockfile. *Done when* a
   downloaded Video Editor, opened in Claude Code on a computer without Node, sets itself up after one "yes" and
   renders a video.
2. **Deployment sector.** Show tools, services and setup answers on the agent page; let the builder add tools.
3. **Helper runs local tools.** Mula Connect installs from `tools.json` and runs local tool calls, so the
   connected Video Editor renders on the owner's computer.
4. **Gateway for one online service.** Google Drive (or Sheets) through Mula's MCP with per-owner sign-in, then
   more services one at a time.

## Open questions

- **Which AIs to support locally.** Claude Code follows `AGENTS.md`/`CLAUDE.md` and can run commands; Codex
  reads `AGENTS.md` too. Others may need their own setup note.
- **Windows.** The steps in `setup/tools.md` need a Windows path for each tool, and the renderer has to be
  tested there.
- **Google's review.** Broad Drive access needs Google's security assessment; narrow access (only files the app
  made or the owner picked) avoids the heaviest one. Pick scopes before building step 4.
- **Disk space.** Remotion with its browser is about 720 MB (measured in step 1); the Deployment sector should
  say so before installing, and offer to remove it.

## What step 1 built

- **`tools.json`** (`server/src/features/icm/tools.py`): two kinds so far, `runtime` (Node.js only) and
  `npm-project`, with one fixed preparation step, `remotion-browser`. A tool's `size_mb` is told to the owner.
- **`setup/tools.md`** is written by Mula from it on every save (`library.put`), so it can't drift. The
  validator warns when the shipped copy is stale, or when `AGENTS.md` doesn't send the AI there.
- **Source files** (`.ts`, `.tsx`) are allowed only inside `tools/<name>/`; uploads skip `node_modules/` and
  `.tools/`, so an agent set up on someone's computer can be zipped and uploaded again.
- **The Video Editor** ships `tools/remotion/` (pinned by `package-lock.json`) and its stage 04 is now
  **Render**: in the shared install, `npx remotion render src/index.ts Edit <video> --props=<spec> --public-dir=<footage folder>`.
  Intake records the footage folder. The render stage writes a video, which a card can't name, so it is edited
  as a file on the agent page, as the old build stage was.
- **Proved on this Mac**, following `setup/tools.md` on a fresh copy: Node 22.12.0 downloaded and checked
  against `SHASUMS256.txt`, `npm ci --ignore-scripts`, the browser download, then a render of a two-clip spec
  that came out at exactly the spec's length (3.5 s) with its captions. An empty spec stops with the renderer's
  message.

Measured sizes: the renderer's libraries are about 210 MB and Remotion's browser about 460 MB on macOS, so a
first setup is about 720 MB, plus Remotion's render cache, which grows with use.

Still open from step 1:

- **Remotion's license.** Remotion is free for individuals and small companies; larger companies need a
  company license from Remotion. The Video Editor should say so before installing, and Mula should check what
  this means for offering it.
- **Windows and Linux** aren't tried yet; the steps name their Node archives, but nothing has run there.
- **Connected mode** can't render yet: an AI reading the agent through Mula's MCP has no `tools/remotion/` on
  its computer, so stage 04 writes `RENDER.md` and asks the owner to download the agent. Step 3 (the helper)
  closes this.

