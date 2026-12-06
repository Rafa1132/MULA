"""Checks a workspace folder against the format in server/icm/harness/references/workspace-format.md.

Covers the mechanical half of the ICM workspace-builder's validation stage (the judgment checks, such
as "CONTEXT.md holds routing only", stay with the harness's Stage 05). Pure: reads files, never
writes, never follows symbolic links. Errors block installing, uploading and saving a workspace;
warnings are shown.
"""

import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from . import tools as agent_tools

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
STAGE = re.compile(r"(\d{2})([-_])([a-z0-9][a-z0-9_-]*)")
FILE_NAME = re.compile(r"[a-z0-9][a-z0-9._-]*")
PLACEHOLDER = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
CONDITIONAL_OPEN = re.compile(r"\{\{\?([A-Z][A-Z0-9_]*)\}\}")
CONDITIONAL_CLOSE = re.compile(r"\{\{/([A-Z][A-Z0-9_]*)\}\}")
BACKTICKED = re.compile(r"`([^`]+)`")
FENCED = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.MULTILINE | re.DOTALL)
INLINE_CODE = re.compile(r"`[^`\n]*`")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)

# Files every ICM tool expects in capitals; they are exempt from the lowercase naming rule.
CONVENTIONAL_NAMES = {"SKILL.md", "CONTEXT.md", "AGENTS.md", "CLAUDE.md", "README.md", "LICENSE", "LICENSE.txt", ".gitkeep"}
ENTRY_LINES = 80        # SKILL.md and stage CONTEXT.md files (ICM quality guardrail)
LAYER0_LINES = 50       # a workspace's AGENTS.md: a routing table, not a description
REFERENCE_LINES = 200   # any other markdown file
MAX_FILE_BYTES = 256_000
MAX_FILES = 1000
DESCRIPTION_CHARS = 1024
QUESTIONNAIRE = PurePosixPath("setup/questionnaire.md")


@dataclass(frozen=True)
class Issue:
    level: str   # "error" or "warning"
    path: str    # relative to the workspace folder ("" for the folder itself)
    check: str
    message: str

    def to_json(self) -> dict:
        return asdict(self)


def has_errors(issues: list[Issue]) -> bool:
    return any(issue.level == "error" for issue in issues)


# --- small markdown readers (each tested on its own) ---------------------------------------------

def frontmatter(text: str) -> dict[str, str] | None:
    """The simple `key: value` frontmatter between two `---` lines at the top, or None."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    values: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return values
        if ":" not in line or line.startswith((" ", "\t")):
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return None


def sections(text: str) -> dict[str, str]:
    """Level-2 sections (`## Name`) by lowercase name, without fenced code counting as headings."""
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    fence = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        if not fence and line.startswith("## "):
            current = found.setdefault(line[3:].strip().lower(), [])
            continue
        if current is not None:
            current.append(line)
    return {name: "\n".join(body) for name, body in found.items()}


def table(body: str) -> tuple[list[str], list[list[str]]]:
    """The first markdown table in `body`: its lowercase header cells and its rows."""
    lines = [line.strip() for line in body.splitlines()]
    for index in range(len(lines) - 1):
        header, rule = lines[index], lines[index + 1]
        if header.startswith("|") and re.fullmatch(r"\|[\s:|-]+\|?", rule) and "-" in rule:
            columns = [cell.lower() for cell in split_row(header)]
            rows = []
            for line in lines[index + 2:]:
                if not line.startswith("|"):
                    break
                rows.append(split_row(line))
            return columns, rows
    return [], []


def split_row(line: str) -> list[str]:
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|"):
        inner = inner[:-1]
    return [cell.strip() for cell in inner.split("|")]


def prose(text: str) -> str:
    """Text with code and comments removed: placeholders shown as examples there are not placeholders."""
    return INLINE_CODE.sub("", FENCED.sub("", HTML_COMMENT.sub("", text)))


# --- paths --------------------------------------------------------------------------------------

def checked_path(raw: str) -> PurePosixPath | None:
    """A relative path with no `..`, no home or absolute start; None if it escapes."""
    text = raw.strip()
    if not text or text.startswith(("/", "~", "\\")) or re.match(r"[A-Za-z]:", text):
        return None
    path = PurePosixPath(text)
    if any(part == ".." for part in path.parts):
        return None
    return path


def fixed_prefix(path: PurePosixPath) -> PurePosixPath:
    """The part before the first `[changes-per-run]` segment."""
    parts = []
    for part in path.parts:
        if "[" in part:
            break
        parts.append(part)
    return PurePosixPath(*parts)


def location_column(columns: list[str], words: tuple[str, ...]) -> int | None:
    """The index of the first column whose header contains one of `words` (File/Location), or None."""
    for word in words:
        for index, column in enumerate(columns):
            if word in column:
                return index
    return None


def cell_paths(row: list[str], column: int | None) -> list[str]:
    """Backticked paths in the location column. Other columns (Why, Section) may quote code freely.
    A table without a location column falls back to every cell."""
    if column is None:
        return [path for cell in row for path in BACKTICKED.findall(cell)]
    if column >= len(row):
        return []
    return BACKTICKED.findall(row[column])


def layer_of(cell: str) -> str:
    value = cell.strip().strip("`").lower().replace("layer", "").strip()
    return value


# --- the validator ------------------------------------------------------------------------------

class _Run:
    def __init__(self, root: Path):
        self.root = root
        self.issues: list[Issue] = []

    def error(self, path, check, message):
        self.issues.append(Issue("error", str(path), check, message))

    def warn(self, path, check, message):
        self.issues.append(Issue("warning", str(path), check, message))

    def read(self, relative: PurePosixPath) -> str | None:
        path = self.root / relative
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                self.error(relative, "file-too-large", f"Files must be under {MAX_FILE_BYTES // 1000} KB.")
                return None
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            self.error(relative, "not-text", "This file isn't UTF-8 text.")
        except OSError as error:
            self.error(relative, "unreadable", f"Couldn't read this file ({error.strerror}).")
        return None


def validate_workspace(folder: Path, expected_name: str | None = None) -> list[Issue]:
    """Every problem found in the workspace at `folder`, errors first. `expected_name` defaults to the folder's name."""
    run = _Run(folder)
    if folder.is_symlink() or not folder.is_dir():
        run.error("", "not-a-folder", "The workspace must be a real folder.")
        return run.issues
    files = walk(run)
    if files is None:
        return sort(run.issues)
    name = expected_name or folder.name
    texts = {path: run.read(path) for path in files if path.suffix == ".md"}
    check_skill(run, texts.get(PurePosixPath("SKILL.md")), name, PurePosixPath("SKILL.md") in files)
    check_layers(run, files, texts)
    check_stages(run, texts)
    check_placeholders(run, texts)
    check_quality(run, files, texts)
    check_tools(run, files, texts)
    return sort(run.issues)


def sort(issues: list[Issue]) -> list[Issue]:
    return sorted(issues, key=lambda issue: (issue.level != "error", issue.path, issue.check))


def walk(run: _Run) -> list[PurePosixPath] | None:
    """Every file in the workspace, relative. Symbolic links are errors and are never followed."""
    found: list[PurePosixPath] = []
    for directory, folders, names in os.walk(run.root, followlinks=False):
        base = Path(directory)
        for entry in [*folders, *names]:
            path = base / entry
            relative = PurePosixPath(path.relative_to(run.root).as_posix())
            if path.is_symlink():
                run.error(relative, "symlink", "Symbolic links aren't allowed in a workspace.")
            elif path.is_file():
                found.append(relative)
        folders[:] = [entry for entry in folders if not (base / entry).is_symlink()]
        if len(found) > MAX_FILES:
            run.error("", "too-many-files", f"A workspace can hold at most {MAX_FILES} files.")
            return None
    return found


def check_skill(run: _Run, text: str | None, name: str, exists: bool) -> None:
    if not exists:
        run.error("SKILL.md", "missing-skill", "Every workspace needs a SKILL.md.")
        return
    if text is None:
        return
    values = frontmatter(text)
    if values is None:
        run.error("SKILL.md", "frontmatter", "SKILL.md must start with frontmatter (--- name / description ---).")
        return
    declared = values.get("name", "")
    if not NAME.fullmatch(declared):
        run.error("SKILL.md", "name", "`name` must be lowercase letters, digits and hyphens, at most 64 characters.")
    elif declared != name:
        run.error("SKILL.md", "name", f"`name` is \"{declared}\" but the folder is \"{name}\"; they must match.")
    description = values.get("description", "")
    if not description:
        run.error("SKILL.md", "description", "`description` is required: say what the workspace produces and when to use it.")
    elif len(description) > DESCRIPTION_CHARS:
        run.error("SKILL.md", "description", f"`description` must be at most {DESCRIPTION_CHARS} characters.")


def stage_folders(run: _Run) -> list[tuple[int, str]]:
    """(number, folder name) for every stage, in order. Bad names are reported."""
    stages_dir = run.root / "stages"
    if not stages_dir.is_dir() or stages_dir.is_symlink():
        run.error("stages", "no-stages", "A workspace needs a stages/ folder with at least one numbered stage.")
        return []
    found: list[tuple[int, str]] = []
    numbers: dict[int, str] = {}
    for entry in sorted(stages_dir.iterdir()):
        if not entry.is_dir() or entry.is_symlink():
            continue
        match = STAGE.fullmatch(entry.name)
        if match is None:
            run.warn(f"stages/{entry.name}", "stage-name", "Stage folders are named like 01-collect; this folder is ignored.")
            continue
        number = int(match.group(1))
        if number in numbers:
            run.error(f"stages/{entry.name}", "duplicate-stage", f"Stage number {match.group(1)} is used twice ({numbers[number]}).")
            continue
        if match.group(2) == "_" or "_" in match.group(3):
            run.warn(f"stages/{entry.name}", "naming", "Use hyphens in stage names (01-collect), not underscores.")
        numbers[number] = entry.name
        found.append((number, entry.name))
    if not found:
        run.error("stages", "no-stages", "A workspace needs at least one numbered stage, such as stages/01-collect/.")
    return found


def check_stages(run: _Run, texts: dict[PurePosixPath, str | None]) -> None:
    stages = stage_folders(run)
    by_name = {name: number for number, name in stages}
    previous: str | None = None
    for number, name in stages:
        relative = PurePosixPath("stages", name, "CONTEXT.md")
        if not (run.root / relative).is_file():
            run.error(relative, "missing-contract", "Every stage needs a CONTEXT.md with Inputs, Process and Outputs.")
            previous = name
            continue
        text = texts.get(relative)
        if text is None:
            previous = name
            continue
        parts = sections(text)
        for required in ("inputs", "process", "outputs"):
            if required not in parts:
                run.error(relative, "contract-section", f"The stage contract has no \"## {required.title()}\" section.")
        reads = check_inputs(run, relative, parts.get("inputs"), number, by_name)
        check_outputs(run, relative, parts.get("outputs"), name)
        if previous is not None and previous not in reads:
            run.warn(relative, "handoff", f"This stage doesn't read {previous}'s output, so the handoff chain is broken here.")
        previous = name


def check_inputs(run: _Run, relative, body: str | None, number: int, stages: dict[str, int]) -> set[str]:
    """Checks each Inputs row by its layer. Returns the stages whose output this stage reads."""
    reads: set[str] = set()
    if body is None:
        return reads
    columns, rows = table(body)
    if not columns:
        run.error(relative, "inputs-table", "Inputs must be a table with a Layer column.")
        return reads
    if "layer" not in columns:
        run.error(relative, "layer-column", "The Inputs table needs a Layer column (3, 4 or user) as its first column.")
        return reads
    layer_index = columns.index("layer")
    location = location_column(columns, ("file", "location"))
    for row in rows:
        if layer_index >= len(row):
            run.error(relative, "layer", "An input row is missing its Layer.")
            continue
        layer = layer_of(row[layer_index])
        paths = cell_paths(row, location)
        if layer == "user":
            continue
        if layer not in ("3", "4"):
            run.error(relative, "layer", f"\"{row[layer_index]}\" isn't a layer; use 3, 4 or user.")
            continue
        if not paths:
            run.error(relative, "input-path", "Every Layer 3 or 4 input names its file in backticks.")
            continue
        for raw in paths:
            if layer == "3":
                check_layer3(run, relative, raw)
            else:
                stage = check_layer4(run, relative, raw, number, stages)
                if stage:
                    reads.add(stage)
    return reads


def check_layer3(run: _Run, relative, raw: str) -> None:
    path = checked_path(raw)
    if path is None:
        run.error(relative, "path-escape", f"`{raw}` must be a path inside the workspace (no /, ~ or ..).")
        return
    target = run.root / fixed_prefix(path)
    if not target.exists():
        run.error(relative, "missing-input", f"`{raw}` doesn't exist in the workspace (Layer 3 paths start at the workspace folder).")


def check_layer4(run: _Run, relative, raw: str, number: int, stages: dict[str, int]) -> str | None:
    path = checked_path(raw)
    if path is None:
        run.error(relative, "path-escape", f"`{raw}` must be a path inside the run folder (no /, ~ or ..).")
        return None
    parts = path.parts
    if len(parts) < 2 or parts[1] != "output" or parts[0] not in stages:
        run.error(relative, "layer4-path", f"`{raw}` must be an earlier stage's output, like 01-collect/output/[file].")
        return None
    if stages[parts[0]] >= number:
        run.error(relative, "stage-order", f"`{raw}` reads a later stage (or itself); stages only read earlier stages.")
        return None
    return parts[0]


def check_outputs(run: _Run, relative, body: str | None, stage: str) -> None:
    if body is None:
        return
    columns, rows = table(body)
    location = location_column(columns, ("location", "file"))
    paths = [path for row in rows for path in cell_paths(row, location)]
    if not paths:
        run.error(relative, "no-outputs", "The Outputs table must name at least one file in backticks.")
        return
    for raw in paths:
        path = checked_path(raw)
        inside = False
        if path is not None:
            parts = path.parts
            inside = (len(parts) >= 1 and parts[0] == "output") or (len(parts) >= 2 and parts[0] == stage and parts[1] == "output")
        if not inside:
            run.error(relative, "output-outside", f"`{raw}` is outside this stage's output/ folder; a stage writes only there.")


def check_placeholders(run: _Run, texts: dict[PurePosixPath, str | None]) -> None:
    used: dict[str, PurePosixPath] = {}
    for path, text in texts.items():
        if text is None or path == QUESTIONNAIRE:
            continue
        check_conditionals(run, path, text)
        for name in PLACEHOLDER.findall(prose(text)):
            used.setdefault(name, path)
    questionnaire = texts.get(QUESTIONNAIRE)
    declared: set[str] = set()
    if questionnaire is not None:
        declared = set(PLACEHOLDER.findall(HTML_COMMENT.sub("", questionnaire)))
    for name, path in sorted(used.items()):
        if name not in declared:
            run.error(path, "placeholder", f"{{{{{name}}}}} has no question in setup/questionnaire.md.")
    for name in sorted(declared - set(used)):
        # Normal once setup has replaced it, so only a warning.
        run.warn(QUESTIONNAIRE, "question", f"{{{{{name}}}}} isn't used in any file (fine if setup already filled it in).")


def check_conditionals(run: _Run, path: PurePosixPath, text: str) -> None:
    """`{{?X}}` and `{{/X}}` sit alone on their lines and wrap whole sections (a heading comes first)."""
    lines = prose_lines(text)
    open_names: list[str] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        for match in CONDITIONAL_OPEN.finditer(line):
            if stripped != match.group(0):
                run.error(path, "conditional", f"{{{{?{match.group(1)}}}}} must be alone on its line and wrap whole sections.")
                continue
            following = next((later.strip() for later in lines[index + 1:] if later.strip()), "")
            if not following.startswith("#"):
                run.error(path, "conditional", f"{{{{?{match.group(1)}}}}} must be followed by a heading: it wraps whole sections only.")
            open_names.append(match.group(1))
        for match in CONDITIONAL_CLOSE.finditer(line):
            if stripped != match.group(0):
                run.error(path, "conditional", f"{{{{/{match.group(1)}}}}} must be alone on its line.")
            elif match.group(1) in open_names:
                open_names.remove(match.group(1))
            else:
                run.error(path, "conditional", f"{{{{/{match.group(1)}}}}} closes a block that was never opened.")
    for name in open_names:
        run.error(path, "conditional", f"{{{{?{name}}}}} is never closed with {{{{/{name}}}}}.")


def prose_lines(text: str) -> list[str]:
    # Keep line structure but blank out code and comments, where examples live.
    def blank(match: re.Match) -> str:
        return "\n" * match.group(0).count("\n")
    without_blocks = FENCED.sub(blank, HTML_COMMENT.sub(blank, text))
    return INLINE_CODE.sub("", without_blocks).splitlines()


AGENTS = PurePosixPath("AGENTS.md")
CLAUDE = PurePosixPath("CLAUDE.md")
ROUTING = PurePosixPath("CONTEXT.md")
CLAUDE_IMPORT = "@AGENTS.md"


def check_layers(run: _Run, files: list[PurePosixPath], texts: dict[PurePosixPath, str | None]) -> None:
    """ICM's Layer 0 (AGENTS.md, with CLAUDE.md importing it) and Layer 1 (the top-level CONTEXT.md).

    Warnings, not errors: workspaces made before Mula followed this layout keep running, and an edit
    chat with the harness adds the files."""
    if AGENTS not in files:
        run.warn(AGENTS, "missing-layer0", "Layer 0 is missing: write AGENTS.md (folder map, triggers, routing, what to load).")
    if CLAUDE not in files:
        run.warn(CLAUDE, "missing-layer0", f"Claude reads Layer 0 from CLAUDE.md: make it the single line {CLAUDE_IMPORT}.")
    elif AGENTS in files:
        claude = texts.get(CLAUDE)
        agents = texts.get(AGENTS)
        if claude is not None and agents is not None and claude.strip() not in (CLAUDE_IMPORT, agents.strip()):
            run.warn(CLAUDE, "layer0-differs", f"CLAUDE.md says something else than AGENTS.md; make it the single line {CLAUDE_IMPORT}.")
    if ROUTING not in files:
        run.warn(ROUTING, "missing-layer1", "Layer 1 is missing: write a top-level CONTEXT.md (task routing, shared resources).")


def check_quality(run: _Run, files: list[PurePosixPath], texts: dict[PurePosixPath, str | None]) -> None:
    for path in files:
        # A tool's project keeps its own language's names (Root.tsx, package-lock.json).
        if in_tool_project(path):
            continue
        for part in path.parts:
            if part not in CONVENTIONAL_NAMES and not FILE_NAME.fullmatch(part):
                run.warn(path, "naming", f"\"{part}\" should be lowercase-with-hyphens with no spaces.")
                break
    for path, text in texts.items():
        if text is None:
            continue
        count = len(text.splitlines())
        entry = path.name in ("SKILL.md", "CONTEXT.md", "AGENTS.md", "CLAUDE.md")
        if path in (AGENTS, CLAUDE) and count > LAYER0_LINES:
            run.warn(path, "length", f"{count} lines; keep Layer 0 under {LAYER0_LINES} lines: it routes, references describe.")
        elif entry and count > ENTRY_LINES:
            run.warn(path, "length", f"{count} lines; keep {path.name} under {ENTRY_LINES} lines (routing only).")
        if not entry and count > REFERENCE_LINES:
            run.warn(path, "length", f"{count} lines; split reference files over {REFERENCE_LINES} lines.")
        if "—" in text:
            run.warn(path, "em-dash", "ICM workspaces avoid em dashes; use -- or a full stop.")


def in_tool_project(path: PurePosixPath) -> bool:
    """Whether `path` is inside a tool's project folder, tools/<name>/ (see tools.py)."""
    return len(path.parts) > 2 and path.parts[0] == "tools"


def check_tools(run: _Run, files: list[PurePosixPath], texts: dict[PurePosixPath, str | None]) -> None:
    """The agent's declared tools (tools.json): valid, their projects complete, and the setup steps Mula writes
    from them current and routed to from Layer 0. Source files are allowed only inside a tool's project."""
    for path in files:
        if path.suffix in agent_tools.CODE_SUFFIXES and not in_tool_project(path):
            run.error(path, "code-file", "Source files belong in a tool's project folder, tools/<name>/.")
    if agent_tools.TOOLS_FILE not in files:
        return
    text = run.read(agent_tools.TOOLS_FILE)
    if text is None:
        return
    try:
        declared = agent_tools.parse(text)
    except agent_tools.ToolsError as error:
        run.error(agent_tools.TOOLS_FILE, "tools", str(error))
        return
    for path, message in agent_tools.problems(declared, set(files)):
        run.error(path, "tools", message)
    if texts.get(agent_tools.GUIDE_FILE) != agent_tools.guide(declared, agent_tools.fingerprints(declared, run.root)):
        run.warn(agent_tools.GUIDE_FILE, "tools-guide", "Missing or out of date; Mula writes it from tools.json when the agent is saved.")
    agents = texts.get(AGENTS)
    if agents is not None and str(agent_tools.GUIDE_FILE) not in agents:
        run.warn(AGENTS, "tools-route", f"This agent declares tools; AGENTS.md should send the AI to `{agent_tools.GUIDE_FILE}` before the first stage.")
