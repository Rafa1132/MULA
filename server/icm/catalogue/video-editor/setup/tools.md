# Tools

Written by Mula from `tools.json`; edit that file, not this one.

This agent needs the tools below on the owner's computer. Before the first stage, and whenever `.tools/ready.json` is missing or doesn't list a tool here, check each one in order.

## Before installing anything

1. Check every tool first, as its section says, and list what is missing.
2. If something is missing, tell the owner what you will install, where, and about how big it is, and ask once. Everything together is about 720 MB. Install nothing they haven't agreed to; without it, stop and say which stage needs it.
3. Download only from the sources named here. Never run other scripts or install other packages.
4. `~` is the owner's home folder (`%USERPROFILE%` on Windows). Everything goes under `~/.mula/tools`, shared by every Mula agent on this computer, so what is already there is used as it is.

## Node.js (`node`)

**Check:** `node --version` prints v20 or later. If it does, use it and go to the next tool.

**Install** Node.js 22.12.0 for this computer, about 50 MB, into `~/.mula/tools/node-v22.12.0` (no admin password, nothing system-wide):

1. From `https://nodejs.org/dist/v22.12.0/`, download `SHASUMS256.txt` and this computer's archive: `node-v22.12.0-darwin-arm64.tar.gz` or `-darwin-x64.tar.gz` (macOS), `-linux-x64.tar.xz` or `-linux-arm64.tar.xz` (Linux), `-win-x64.zip` or `-win-arm64.zip` (Windows).
2. Check the archive's SHA-256 against its line in `SHASUMS256.txt` (`shasum -a 256` on macOS and Linux, `Get-FileHash` in PowerShell). If they differ, delete it and stop.
3. Unpack it into `~/.mula/tools/node-v22.12.0`, so that `node` is in its `bin/` folder (`~/.mula/tools/node-v22.12.0` itself on Windows).
4. For every command this agent runs, put that folder first on `PATH`.

## Remotion renderer (`remotion`)

Shared install: `~/.mula/tools/remotion-52ea477aad39`. The name ends in a fingerprint of `tools/remotion/`, so any agent with this same project uses this one install.

**Check:** `~/.mula/tools/remotion-52ea477aad39/mula-installed.json` exists. If it does, it is complete: use it and go to the next tool. If the folder exists without that file, an install stopped halfway: delete the folder and install.

**Install,** about 210 MB:

1. Copy everything in this agent's `tools/remotion/` except `node_modules/` into `~/.mula/tools/remotion-52ea477aad39`.
2. In `~/.mula/tools/remotion-52ea477aad39`, run `npm ci --ignore-scripts`: it installs exactly the versions in `package-lock.json` from the npm registry, checking each package's hash, without running any package's own scripts.
3. In `~/.mula/tools/remotion-52ea477aad39`, run `npx remotion browser ensure`: it downloads Remotion's browser (Chrome Headless Shell), which draws each frame, about 460 MB.
4. Write `~/.mula/tools/remotion-52ea477aad39/mula-installed.json` with today's date, last, so the install counts only once every step worked.

## When everything is ready

Write `.tools/ready.json` in this agent's folder: a JSON object with, for each tool id, the version found or installed and the full path of its folder, and today's date. Stages find the tools there; later runs read it and skip these checks.
