"""An agent's tools: what it needs on the owner's computer, and the setup steps Mula writes for it.

An agent declares its tools in `tools.json` at the top of its folder. It is data, never a script: each tool
is one of a few kinds Mula knows how to install, from sources Mula allows. From it Mula writes
`setup/tools.md`, plain steps any AI that can run commands follows before the first stage, so a downloaded
agent sets itself up with no Mula at all (docs/design/agent-tools.md). The owner agrees once; the AI then
records what it found or installed, and where, in `.tools/ready.json` in the agent's folder.

Everything is installed once per computer under `~/.mula/tools/`, shared by every agent. An npm project goes
in a folder named after a fingerprint of its files (`remotion-3f9a01bc2d4e`): agents with the same project
share one install, and a changed project gets a new folder instead of reusing a stale one.
"""

import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError

TOOLS_FILE = PurePosixPath("tools.json")
GUIDE_FILE = PurePosixPath("setup/tools.md")
READY_FILE = ".tools/ready.json"
# Where the AI keeps what it installs, shared by every agent on the computer.
TOOLS_HOME = "~/.mula/tools"
# Written into a shared install's folder once it is complete, so a half-finished install is never reused.
INSTALLED_MARK = "mula-installed.json"
# What running an agent locally adds to its folder; never part of the agent (or of a project's fingerprint).
LOCAL_ONLY = {"node_modules", ".tools"}
# What operating systems add to folders; also left out of fingerprints.
SYSTEM_FILES = {".DS_Store", "Thumbs.db"}
# Source files are allowed only inside a tool's project folder (tools/<name>/), never elsewhere.
CODE_SUFFIXES = {".ts", ".tsx"}
TOOL_ID = r"^[a-z][a-z0-9-]{0,31}$"
VERSION = r"^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Runtime(Strict):
    """A program the agent runs, installed from its maker's own downloads when it's missing or too old."""
    id: str = Field(pattern=TOOL_ID)
    kind: Literal["runtime"]
    name: str = Field(min_length=1, max_length=60)
    runtime: Literal["node"]
    # The oldest major version the agent works with; an older or missing one means installing `install`.
    minimum: int = Field(ge=1, le=999)
    install: str = Field(pattern=VERSION)


class NpmProject(Strict):
    """Libraries, pinned exactly by the project's own lockfile, installed inside the agent's folder."""
    id: str = Field(pattern=TOOL_ID)
    kind: Literal["npm-project"]
    name: str = Field(min_length=1, max_length=60)
    path: str = Field(pattern=r"^tools/[a-z0-9][a-z0-9-]{0,31}$")
    needs: list[str] = Field(default_factory=list, max_length=5)
    # Fixed steps Mula knows, run after installing; never free-form commands.
    prepare: list[Literal["remotion-browser"]] = Field(default_factory=list, max_length=5)
    # Roughly how much the install takes, told to the owner before they agree.
    size_mb: int = Field(ge=1, le=5000)


Tool = Annotated[Union[Runtime, NpmProject], Field(discriminator="kind")]


class ToolsFile(Strict):
    version: Literal[1]
    tools: list[Tool] = Field(min_length=1, max_length=10)


class ToolsError(ValueError):
    """`tools.json` can't be used; the message says why, for the owner."""


# What each fixed preparation step does, in the guide's words: what it is, its size, and the command.
PREPARE = {
    "remotion-browser": ("Remotion's browser (Chrome Headless Shell), which draws each frame", 460,
                         "npx remotion browser ensure"),
}


def parse(text: str) -> ToolsFile:
    """The tools in `text` (tools.json), or ToolsError saying what's wrong with it."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ToolsError(f"tools.json isn't valid JSON (line {error.lineno}).") from error
    try:
        return ToolsFile.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise ToolsError(f"tools.json: {where}: {first['msg']}.") from error


def problems(tools: ToolsFile, files: set[PurePosixPath]) -> list[tuple[str, str]]:
    """What's wrong with the declared tools against the agent's files, as (path, message) pairs."""
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for tool in tools.tools:
        if tool.id in seen:
            found.append((str(TOOLS_FILE), f"Two tools are called \"{tool.id}\"."))
        if isinstance(tool, Runtime) and int(tool.install.split(".")[0]) < tool.minimum:
            found.append((str(TOOLS_FILE), f"{tool.name}: the version to install ({tool.install}) is older than the minimum ({tool.minimum})."))
        if isinstance(tool, NpmProject):
            for needed in tool.needs:
                if needed not in seen:
                    found.append((str(TOOLS_FILE), f"{tool.name} needs \"{needed}\", which must be declared before it."))
            for name in ("package.json", "package-lock.json"):
                if PurePosixPath(tool.path, name) not in files:
                    found.append((tool.path, f"{tool.name} needs {tool.path}/{name}; the lockfile pins every library exactly."))
        seen.add(tool.id)
    return found


def project_files(folder: Path) -> list[PurePosixPath]:
    """The files of an npm project folder, relative and sorted, without what installing it adds."""
    found = []
    for path in folder.rglob("*"):
        relative = path.relative_to(folder)
        if any(part in LOCAL_ONLY for part in relative.parts) or path.name in SYSTEM_FILES:
            continue
        if path.is_file() and not path.is_symlink():
            found.append(PurePosixPath(relative.as_posix()))
    return sorted(found)


def fingerprint(folder: Path) -> str:
    """12 hex characters that change whenever any file of the project changes (names and contents)."""
    digest = hashlib.sha256()
    for relative in project_files(folder):
        digest.update(str(relative).encode() + b"\0")
        digest.update((folder / relative).read_bytes() + b"\0")
    return digest.hexdigest()[:12]


def fingerprints(tools: ToolsFile, agent: Path) -> dict[str, str]:
    """Each npm project's fingerprint, by tool id, from the agent's folder."""
    found = {}
    for tool in tools.tools:
        if isinstance(tool, NpmProject):
            found[tool.id] = fingerprint(agent / tool.path)
    return found


def install_folder(tool: NpmProject, key: str) -> str:
    return f"{TOOLS_HOME}/{tool.id}-{key}"


def guide(tools: ToolsFile, keys: dict[str, str]) -> str:
    """`setup/tools.md`: the steps to check and install every tool, in order, for any AI that runs commands.
    `keys` are the npm projects' fingerprints (see `fingerprints`), which name their shared folders."""
    total = sum(tool_size(tool) for tool in tools.tools)
    lines = [
        "# Tools", "",
        "Written by Mula from `tools.json`; edit that file, not this one.", "",
        "This agent needs the tools below on the owner's computer. Before the first stage, and whenever "
        f"`{READY_FILE}` is missing or doesn't list a tool here, check each one in order.", "",
        "## Before installing anything", "",
        "1. Check every tool first, as its section says, and list what is missing.",
        "2. If something is missing, tell the owner what you will install, where, and about how big it is, "
        f"and ask once. Everything together is about {total} MB. Install nothing they haven't agreed to; without "
        "it, stop and say which stage needs it.",
        "3. Download only from the sources named here. Never run other scripts or install other packages.",
        f"4. `~` is the owner's home folder (`%USERPROFILE%` on Windows). Everything goes under `{TOOLS_HOME}`, "
        "shared by every Mula agent on this computer, so what is already there is used as it is.", "",
    ]
    for tool in tools.tools:
        if isinstance(tool, Runtime):
            lines += node_section(tool)
        else:
            lines += npm_section(tool, keys[tool.id])
    lines += [
        "## When everything is ready", "",
        f"Write `{READY_FILE}` in this agent's folder: a JSON object with, for each tool id, the version found or "
        "installed and the full path of its folder, and today's date. Stages find the tools there; later runs "
        "read it and skip these checks.", "",
    ]
    return "\n".join(lines)


def node_section(tool: Runtime) -> list[str]:
    version = tool.install
    folder = f"{TOOLS_HOME}/node-v{version}"
    return [
        f"## {tool.name} (`{tool.id}`)", "",
        f"**Check:** `node --version` prints v{tool.minimum} or later. If it does, use it and go to the next tool.", "",
        f"**Install** Node.js {version} for this computer, about 50 MB, into `{folder}` (no admin password, nothing "
        "system-wide):", "",
        f"1. From `https://nodejs.org/dist/v{version}/`, download `SHASUMS256.txt` and this computer's archive: "
        f"`node-v{version}-darwin-arm64.tar.gz` or `-darwin-x64.tar.gz` (macOS), `-linux-x64.tar.xz` or "
        f"`-linux-arm64.tar.xz` (Linux), `-win-x64.zip` or `-win-arm64.zip` (Windows).",
        "2. Check the archive's SHA-256 against its line in `SHASUMS256.txt` (`shasum -a 256` on macOS and Linux, "
        "`Get-FileHash` in PowerShell). If they differ, delete it and stop.",
        f"3. Unpack it into `{folder}`, so that `node` is in its `bin/` folder (`{folder}` itself on Windows).",
        "4. For every command this agent runs, put that folder first on `PATH`.", "",
    ]


def npm_section(tool: NpmProject, key: str) -> list[str]:
    folder = install_folder(tool, key)
    lines = [
        f"## {tool.name} (`{tool.id}`)", "",
        f"Shared install: `{folder}`. The name ends in a fingerprint of `{tool.path}/`, so any agent with this "
        "same project uses this one install.", "",
        f"**Check:** `{folder}/{INSTALLED_MARK}` exists. If it does, it is complete: use it and go to the next tool. "
        f"If the folder exists without that file, an install stopped halfway: delete the folder and install.", "",
        f"**Install,** about {tool.size_mb} MB:", "",
        f"1. Copy everything in this agent's `{tool.path}/` except `node_modules/` into `{folder}`.",
        f"2. In `{folder}`, run `npm ci --ignore-scripts`: it installs exactly the versions in `package-lock.json` "
        "from the npm registry, checking each package's hash, without running any package's own scripts.",
    ]
    step = 3
    for name in tool.prepare:
        what, size, command = PREPARE[name]
        lines.append(f"{step}. In `{folder}`, run `{command}`: it downloads {what}, about {size} MB.")
        step += 1
    lines.append(f"{step}. Write `{folder}/{INSTALLED_MARK}` with today's date, last, so the install counts only once "
                 "every step worked.")
    lines.append("")
    return lines


def tool_size(tool: Runtime | NpmProject) -> int:
    if isinstance(tool, Runtime):
        return 50
    return tool.size_mb + sum(PREPARE[name][1] for name in tool.prepare)


def write_guide(folder: Path) -> None:
    """Writes `setup/tools.md` from the agent's `tools.json`, if it has one. Raises ToolsError if it can't be read."""
    source = folder / TOOLS_FILE
    if not source.is_file() or source.is_symlink():
        return
    tools = parse(source.read_text(encoding="utf-8"))
    target = folder / GUIDE_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(guide(tools, fingerprints(tools, folder)), encoding="utf-8")
