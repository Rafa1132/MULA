"""Builds an agent's ICM files from what the owner wrote in the agent builder (the web page at /agents/new).

The page sends each layer as plain fields; this module turns them into the files Mula's format asks for
(references/workspace-format.md in the harness), so people write content and never table syntax:

- SKILL.md, AGENTS.md and CLAUDE.md (Layer 0) and CONTEXT.md (Layer 1) are generated from the name,
  the purpose, the overview and the stages.
- Each stage becomes stages/NN-slug/CONTEXT.md (Layer 2) with Inputs, Process and Outputs tables, in
  the order the stages were sent.
- Shared files and each stage's references are Layer 3. Layer 4 is never written: a stage's input that
  reads an earlier stage's output is resolved here to that stage's output path.

`compose` is pure: it returns {relative path: text}. The caller writes the files and runs the validator.
"""

import re
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

NAME_PATTERN = r"^[a-z0-9][a-z0-9-]{0,63}$"
# Reference and output files: lowercase-with-hyphens, plain text formats only (uploads allow the same).
REFERENCE_FILE = r"^[a-z0-9][a-z0-9-]{0,62}\.md$"
OUTPUT_FILE = r"^[a-z0-9][a-z0-9-]{0,62}\.(md|csv|json|txt)$"
# Any other file in the agent's folder a stage can read (`resources/platforms.md`): lowercase folders and
# names, one extension. No segment may start with a dot, so `..` and hidden files can't be named.
AGENT_FILE = r"^[a-z0-9][a-z0-9_-]*(/[a-z0-9][a-z0-9_-]*)*\.[a-z0-9]+$"

LINE = 300          # one-line fields: titles, table cells, steps
PARAGRAPH = 1000    # short prose: purpose, overview, summaries
DOCUMENT = 20_000   # a reference file's body


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ReferenceFile(Strict):
    file: str = Field(pattern=REFERENCE_FILE)
    text: str = Field(max_length=DOCUMENT)


class StageInput(Strict):
    """One row of a stage's Inputs table.

    layer "user": something the owner gives in the chat (`what`).
    layer "3": a shared file (`source` "shared"), one of this stage's references (`source` "stage"), or
      another file already in the agent's folder, by its path (`source` "agent", such as
      `resources/platforms.md`; only when editing a saved agent stage by stage, where the file exists).
    layer "4": output number `output` of the earlier stage number `stage` (both counted from 0)."""
    layer: str = Field(pattern=r"^(user|3|4)$")
    what: str = Field(default="", max_length=LINE)
    why: str = Field(default="", max_length=LINE)
    source: str = Field(default="", pattern=r"^(|shared|stage|agent)$")
    file: str = Field(default="", max_length=160)
    stage: int = Field(default=-1, ge=-1, le=49)
    output: int = Field(default=-1, ge=-1, le=19)


class StageOutput(Strict):
    artifact: str = Field(min_length=1, max_length=LINE)
    file: str = Field(pattern=OUTPUT_FILE)
    format: str = Field(default="", max_length=LINE)


class Stage(Strict):
    title: str = Field(min_length=1, max_length=80)
    summary: str = Field(default="", max_length=PARAGRAPH)
    inputs: list[StageInput] = Field(default_factory=list, max_length=20)
    process: list[str] = Field(min_length=1, max_length=30)
    outputs: list[StageOutput] = Field(min_length=1, max_length=10)
    references: list[ReferenceFile] = Field(default_factory=list, max_length=20)


class AgentSpec(Strict):
    name: str = Field(pattern=NAME_PATTERN)
    title: str = Field(min_length=1, max_length=80)
    # Empty, or with no stages, the agent is saved as a Draft: the validator flags what's missing, and a
    # Draft can't be added to a project until it's filled in (library.create_agent).
    description: str = Field(max_length=1024)
    # The opening line of AGENTS.md and SKILL.md. Empty (the configuration page's default) means the
    # description, so an agent is described once; older agents may still carry a purpose of their own.
    purpose: str = Field(default="", max_length=PARAGRAPH)
    overview: str = Field(default="", max_length=PARAGRAPH)
    shared: list[ReferenceFile] = Field(default_factory=list, max_length=20)
    stages: list[Stage] = Field(max_length=20)


class ComposeError(ValueError):
    """Something the builder sent that can't become a valid agent; the message is for the owner."""


def one_line(text: str) -> str:
    """Free text made safe for one line: no line breaks, so it can't start a heading or a new section."""
    return " ".join(text.split())


def cell(text: str) -> str:
    """Free text made safe for a table cell: one line, no column breaks, no code spans (paths are ours)."""
    return one_line(text).replace("|", "/").replace("`", "'")


def stage_slug(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-")
    if not slug:
        return "stage"
    return slug


def stage_folders(stages: list[Stage]) -> list[str]:
    """01-collect, 02-analyse, ... in the order sent: that order is the stage order."""
    return [f"{number:02d}-{stage_slug(stage.title)}" for number, stage in enumerate(stages, start=1)]


def output_path(folder: str, output: StageOutput) -> str:
    """Where a run writes this output, relative to the run folder (also the next stages' Layer 4 path)."""
    return f"{folder}/output/[run-slug]-{output.file}"


def input_location(spec: AgentSpec, folders: list[str], index: int, item: StageInput, others: frozenset[str]) -> str:
    """The Inputs table's location cell for one input, checked against what the builder sent. `others` are
    the agent's other files a stage may read by path (see `other_files`); empty for a new agent."""
    stage = spec.stages[index]
    if item.layer == "user":
        return "`(conversation)`"
    if item.layer == "3":
        if item.source == "shared":
            if item.file not in {shared.file for shared in spec.shared}:
                raise ComposeError(f"Stage “{stage.title}” reads shared/{item.file}, which isn't one of the shared files.")
            return f"`shared/{item.file}`"
        if item.source == "stage":
            if item.file not in {reference.file for reference in stage.references}:
                raise ComposeError(f"Stage “{stage.title}” reads the reference {item.file}, which this stage doesn't have.")
            return f"`stages/{folders[index]}/references/{item.file}`"
        if item.source == "agent":
            if item.file not in others or not re.fullmatch(AGENT_FILE, item.file):
                raise ComposeError(f"Stage “{stage.title}” reads {item.file}, which isn't a file in this agent.")
            return f"`{item.file}`"
        raise ComposeError(f"Stage “{stage.title}” has a Layer 3 input without a file.")
    # Layer 4: an earlier stage's output. A later stage, or itself, would break the run's order.
    if item.stage < 0 or item.stage >= index:
        raise ComposeError(f"Stage “{stage.title}” reads a stage that doesn't come before it. Stages only read earlier stages.")
    source = spec.stages[item.stage]
    if item.output < 0 or item.output >= len(source.outputs):
        raise ComposeError(f"Stage “{stage.title}” reads an output that stage “{source.title}” doesn't have.")
    return f"`{output_path(folders[item.stage], source.outputs[item.output])}`"


def input_row(spec: AgentSpec, folders: list[str], index: int, item: StageInput, others: frozenset[str]) -> str:
    location = input_location(spec, folders, index, item, others)
    sources = {"user": "Owner", "3": "Reference", "4": "Previous stage"}
    what = cell(item.what)
    if item.layer != "user" and not what:
        what = "Full file"
    return f"| {item.layer} | {sources[item.layer]} | {location} | {what} | {cell(item.why)} |"


def stage_context(spec: AgentSpec, folders: list[str], index: int, others: frozenset[str] = frozenset()) -> str:
    stage = spec.stages[index]
    lines = [f"# Stage {index + 1:02d}: {one_line(stage.title)}", ""]
    if stage.summary.strip():
        lines += [one_line(stage.summary), ""]
    lines += ["## Inputs", "",
              "| Layer | Source | File/Location | Section/Scope | Why |",
              "|-------|--------|---------------|---------------|-----|"]
    lines += [input_row(spec, folders, index, item, others) for item in stage.inputs]
    lines += ["", "## Process", ""]
    steps = [one_line(step) for step in stage.process if step.strip()]
    if not steps:
        raise ComposeError(f"Stage “{stage.title}” needs at least one step in its process.")
    lines += [f"{number}. {step}" for number, step in enumerate(steps, start=1)]
    lines += ["", "## Outputs", "",
              "| Artifact | Location | Format |",
              "|----------|----------|--------|"]
    lines += [f"| {cell(item.artifact)} | `output/[run-slug]-{item.file}` | {cell(item.format)} |" for item in stage.outputs]
    return "\n".join(lines) + "\n"


def intro(spec: AgentSpec) -> str:
    """What the agent is for, as one line: its purpose, or its description when it has no separate one."""
    if spec.purpose.strip():
        return one_line(spec.purpose)
    return one_line(spec.description)


def skill(spec: AgentSpec) -> str:
    return (f"---\nname: {spec.name}\ndescription: {one_line(spec.description)}\n---\n\n"
            f"# {one_line(spec.title)}\n\n{intro(spec)} Start at `AGENTS.md`, then `CONTEXT.md`.\n")


def agents(spec: AgentSpec, folders: list[str], today: str) -> str:
    """Layer 0: where am I. Generated so it stays short and routes without describing (format: under 50 lines)."""
    tree = [f"{spec.name}/",
            "├── AGENTS.md, CLAUDE.md     (you are here: Layer 0)",
            "├── CONTEXT.md               (Layer 1: task routing)",
            "├── SKILL.md                 (makes the folder a skill)"]
    if spec.shared:
        tree.append("├── shared/                  (Layer 3: facts every stage uses)")
    listed = "none yet"
    if folders:
        listed = ", ".join(folders)
    tree.append(f"└── stages/                  ({listed})")
    lines = [f"# {one_line(spec.title)}", "", f"{intro(spec)} Last updated: {today}", "",
             "## Folder Map", "", "```", *tree, "```", "",
             "## Runs", "",
             "Each chat is one run. Write every stage's outputs in the run folder the chat names, "
             "under `[stage]/output/`, never in this folder.", "",
             "## Triggers", "", "| Keyword | Action |", "|---------|--------|",
             f"| `status` | Show which of the {len(folders)} stages in this run are COMPLETE or PENDING |", "",
             "## Routing", "", "| Task | Go To |", "|------|-------|"]
    lines += [f"| {cell(stage.title)} | `stages/{folder}/CONTEXT.md` |" for stage, folder in zip(spec.stages, folders)]
    return "\n".join(lines) + "\n"


def routing(spec: AgentSpec, folders: list[str], today: str) -> str:
    """Layer 1: where do I go. The task table follows the stages; shared files are listed as resources."""
    lines = [f"# {one_line(spec.title)}: Routing", "", f"Last updated: {today}", ""]
    if spec.overview.strip():
        lines += [one_line(spec.overview), ""]
    lines += ["## Task Routing", "", "| Task Type | Go To | Description |", "|-----------|-------|-------------|"]
    lines += [f"| {cell(stage.title)} | `stages/{folder}/CONTEXT.md` | {cell(stage.summary)} |"
              for stage, folder in zip(spec.stages, folders)]
    if spec.shared:
        lines += ["", "## Shared Resources", "", "| Resource | Location |", "|----------|----------|"]
        lines += [f"| {cell(item.file)} | `shared/{item.file}` |" for item in spec.shared]
    return "\n".join(lines) + "\n"


def compose(spec: AgentSpec, today: str | None = None) -> dict[str, str]:
    """Every file of the agent, by path relative to its folder. Raises ComposeError for wiring that can't work."""
    when = today or date.today().isoformat()
    folders = stage_folders(spec.stages)
    files = {
        "SKILL.md": skill(spec),
        "AGENTS.md": agents(spec, folders, when),
        "CLAUDE.md": "@AGENTS.md\n",
        "CONTEXT.md": routing(spec, folders, when),
    }
    if len({item.file for item in spec.shared}) != len(spec.shared):
        raise ComposeError("Two shared files have the same name.")
    for item in spec.shared:
        files[f"shared/{item.file}"] = item.text.rstrip() + "\n"
    for index, (stage, folder) in enumerate(zip(spec.stages, folders)):
        if len({item.file for item in stage.outputs}) != len(stage.outputs):
            raise ComposeError(f"Stage “{stage.title}” has two outputs with the same file name.")
        if len({item.file for item in stage.references}) != len(stage.references):
            raise ComposeError(f"Stage “{stage.title}” has two references with the same name.")
        files[f"stages/{folder}/CONTEXT.md"] = stage_context(spec, folders, index)
        for reference in stage.references:
            files[f"stages/{folder}/references/{reference.file}"] = reference.text.rstrip() + "\n"
    return files


# --- reading an agent back ---------------------------------------------------------------------------
#
# The agent dashboard edits stages with the builder's own editor, so it needs the builder's fields back.
# `read_back` parses files in the shape `compose` writes. An agent is editable as stages only when
# composing what was read gives back exactly the same files (`editable_spec`): anything else, such as a
# Catalogue agent with a questionnaire or a file edited by hand, would lose what the builder doesn't
# model, so it is edited file by file instead.

TODAY = re.compile(r"Last updated: (\d{4}-\d{2}-\d{2})$")
STAGE_HEADING = re.compile(r"^# Stage \d{2}: (.+)$")
CODE = re.compile(r"^`([^`]+)`$")
SKILL_TAIL = " Start at `AGENTS.md`, then `CONTEXT.md`."
FORMATS = {"md": "Markdown", "csv": "CSV table", "json": "JSON", "txt": "Plain text"}


class NotBuilderShaped(ValueError):
    """The files aren't in the shape `compose` writes."""


def table_rows(lines: list[str], heading: str) -> list[list[str]]:
    """The cells of each row of the table under `## heading`, header and divider left out."""
    try:
        start = lines.index(f"## {heading}")
    except ValueError as error:
        raise NotBuilderShaped(heading) from error
    rows = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("|"):
            rows.append([cell_text.strip() for cell_text in line.strip().strip("|").split("|")])
    return rows[2:]


def unquote(location: str) -> str:
    match = CODE.match(location)
    if not match:
        raise NotBuilderShaped(location)
    return match.group(1)


def read_stage(text: str, folder: str, folders: list[str], stages_outputs: list[list[str]],
               others: frozenset[str] = frozenset()) -> tuple[dict, list[str]]:
    """One stage's builder fields. Layer 4 inputs are turned back into positions using the earlier
    stages' output file names (`stages_outputs`); a Layer 3 path among `others` is read by its path."""
    lines = text.split("\n")
    heading = STAGE_HEADING.match(lines[0])
    if not heading:
        raise NotBuilderShaped(folder)
    summary = ""
    if len(lines) > 2 and lines[2] and not lines[2].startswith("## "):
        summary = lines[2]
    inputs = []
    for row in table_rows(lines, "Inputs"):
        if len(row) != 5:
            raise NotBuilderShaped(folder)
        layer, _source, location, what, why = row
        path = unquote(location)
        item: dict = {"layer": layer, "what": what, "why": why}
        if layer != "user" and what == "Full file":
            item["what"] = ""
        if layer == "user":
            pass  # Given in the chat; there is no file to resolve.
        elif layer == "3" and path.startswith("shared/"):
            item.update(source="shared", file=path.removeprefix("shared/"))
        elif layer == "3" and path.startswith(f"stages/{folder}/references/"):
            item.update(source="stage", file=path.removeprefix(f"stages/{folder}/references/"))
        elif layer == "3" and path in others:
            item.update(source="agent", file=path)
        elif layer == "4":
            source_folder, _, rest = path.partition("/output/[run-slug]-")
            if source_folder not in folders or not rest:
                raise NotBuilderShaped(path)
            stage = folders.index(source_folder)
            # Only earlier stages have been read, so a later one (which compose refuses anyway) fails here.
            if stage >= len(stages_outputs) or rest not in stages_outputs[stage]:
                raise NotBuilderShaped(path)
            item.update(stage=stage, output=stages_outputs[stage].index(rest))
        else:
            raise NotBuilderShaped(path)
        inputs.append(item)
    try:
        start = lines.index("## Process")
    except ValueError as error:
        raise NotBuilderShaped(folder) from error
    process = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        step = re.match(r"^\d+\. (.+)$", line)
        if step:
            process.append(step.group(1))
    outputs = []
    files = []
    for row in table_rows(lines, "Outputs"):
        if len(row) != 3:
            raise NotBuilderShaped(folder)
        artifact, location, format_text = row
        # `output/...` and `<this stage>/output/...` are the same folder (the validator takes both).
        file = unquote(location).removeprefix(f"{folder}/").removeprefix("output/[run-slug]-")
        outputs.append({"artifact": artifact, "file": file, "format": format_text})
        files.append(file)
    return {"title": heading.group(1), "summary": summary, "inputs": inputs, "process": process, "outputs": outputs}, files


def read_back(files: dict[str, str]) -> tuple[AgentSpec, str]:
    """The builder's fields for an agent's files, and the date in them. Raises NotBuilderShaped."""
    try:
        skill = files["SKILL.md"].split("\n")
        name = skill[1].removeprefix("name: ")
        description = skill[2].removeprefix("description: ")
        title = skill[5].removeprefix("# ")
        purpose = skill[7]
        if skill[0] != "---" or skill[3] != "---" or not purpose.endswith(SKILL_TAIL):
            raise NotBuilderShaped("SKILL.md")
        purpose = purpose.removesuffix(SKILL_TAIL)
        # The same words as the description: it has no purpose of its own (see AgentSpec.purpose).
        if purpose == one_line(description):
            purpose = ""
        routing = files["CONTEXT.md"].split("\n")
        today = TODAY.match(routing[2])
        if not today:
            raise NotBuilderShaped("CONTEXT.md")
        overview = ""
        if routing[4] != "## Task Routing":
            overview = routing[4]
    except (KeyError, IndexError) as error:
        raise NotBuilderShaped(str(error)) from error
    shared = [{"file": path.removeprefix("shared/"), "text": text.rstrip("\n")}
              for path, text in sorted(files.items()) if path.startswith("shared/")]
    folders = sorted({path.split("/")[1] for path in files if path.startswith("stages/")})
    stages: list[dict] = []
    outputs_by_stage: list[list[str]] = []
    for folder in folders:
        contract = files.get(f"stages/{folder}/CONTEXT.md")
        if contract is None:
            raise NotBuilderShaped(folder)
        stage, outputs = read_stage(contract, folder, folders, outputs_by_stage)
        prefix = f"stages/{folder}/references/"
        stage["references"] = [{"file": path.removeprefix(prefix), "text": text.rstrip("\n")}
                               for path, text in sorted(files.items()) if path.startswith(prefix)]
        stages.append(stage)
        outputs_by_stage.append(outputs)
    data = {"name": name, "title": title, "description": description, "purpose": purpose,
            "overview": overview, "shared": shared, "stages": stages}
    try:
        return AgentSpec.model_validate(data), today.group(1)
    except ValueError as error:
        raise NotBuilderShaped(str(error)) from error


def editable_spec(files: dict[str, str]) -> AgentSpec | None:
    """The agent as builder fields, only if composing them writes exactly these files; else None."""
    try:
        spec, today = read_back(files)
        if compose(spec, today=today) == files:
            return spec
    except (NotBuilderShaped, ComposeError):
        return None
    return None


# --- one stage at a time -----------------------------------------------------------------------------
#
# Any agent's stages can be configured one by one, even when the agent as a whole isn't in the builder's
# shape (a Catalogue agent with a questionnaire, say): only that stage's CONTEXT.md and references are
# rewritten, and every other file stays as it is. A stage qualifies when its contract reads back to the
# same text, apart from naming its outputs `<stage>/output/...` instead of `output/...`.


def shared_files(files: dict[str, str]) -> list[ReferenceFile]:
    """The agent's shared files the stage editor can name as Layer 3 inputs (Markdown, builder-style names)."""
    found = []
    for path, text in sorted(files.items()):
        name = path.removeprefix("shared/")
        if path.startswith("shared/") and re.fullmatch(REFERENCE_FILE, name):
            found.append(ReferenceFile(file=name, text=text.rstrip("\n")))
    return found


def with_shared(files: dict[str, str], shared: list[ReferenceFile]) -> dict[str, str]:
    """`files` with the shared files the stage editor offers (see `shared_files`) replaced by `shared`, as a
    set: ones left out are removed. Any other file under shared/ stays. Raises ComposeError for two shared
    files with one name."""
    if len({item.file for item in shared}) != len(shared):
        raise ComposeError("Two shared files have the same name.")
    replaced = {f"shared/{item.file}" for item in shared_files(files)}
    result = {path: text for path, text in files.items() if path not in replaced}
    for item in shared:
        result[f"shared/{item.file}"] = item.text.rstrip() + "\n"
    return result


def other_files(files: dict[str, str]) -> list[str]:
    """The agent's other files a stage can read by path (`resources/platforms.md`, `setup/questionnaire.md`):
    everything outside the stage folders and the four ICM files, except the shared files `shared_files`
    already offers. Lets the stage editor keep agents that keep their references in folders of their own."""
    offered = {f"shared/{item.file}" for item in shared_files(files)}
    top = {"AGENTS.md", "CLAUDE.md", "CONTEXT.md", "SKILL.md"}
    return sorted(path for path in files
                  if path not in top and path not in offered and not path.startswith("stages/")
                  and re.fullmatch(AGENT_FILE, path))


def stage_folders_in(files: dict[str, str]) -> list[str]:
    return sorted({path.split("/")[1] for path in files if path.startswith("stages/") and path.count("/") >= 2})


def frame(stages: list[Stage], shared: list[ReferenceFile]) -> AgentSpec:
    """An AgentSpec holding only what rendering a stage contract reads (its stages and shared files)."""
    return AgentSpec.model_construct(stages=stages, shared=shared)


def render_stage(stages: list[Stage], shared: list[ReferenceFile], folders: list[str], index: int,
                 others: frozenset[str]) -> str:
    return stage_context(frame(stages, shared), folders, index, others)


def read_stages(files: dict[str, str]) -> list[tuple[str, Stage | None]]:
    """Each stage folder with its builder fields, or None for a stage the editor can't change exactly. A
    stage that reads an unreadable one is unreadable too, since its Layer 4 input can't be resolved."""
    folders = stage_folders_in(files)
    shared = shared_files(files)
    others = frozenset(other_files(files))
    found: list[tuple[str, Stage | None]] = []
    stages: list[Stage] = []
    outputs_by_stage: list[list[str]] = []
    for index, folder in enumerate(folders):
        contract = files.get(f"stages/{folder}/CONTEXT.md")
        stage = None
        outputs: list[str] = []
        try:
            if contract is None:
                raise NotBuilderShaped(folder)
            data, outputs = read_stage(contract, folder, folders, outputs_by_stage, others)
            prefix = f"stages/{folder}/references/"
            data["references"] = [{"file": path.removeprefix(prefix), "text": text.rstrip("\n")}
                                  for path, text in sorted(files.items()) if path.startswith(prefix)]
            stage = Stage.model_validate(data)
            # Exact apart from the output folder's spelling; anything else (an extra section) would be lost.
            rendered = render_stage([*stages, stage], shared, folders, index, others)
            if rendered != contract.replace(f"`{folder}/output/", "`output/"):
                stage = None
        except (NotBuilderShaped, ComposeError, ValueError):
            stage = None
        if stage is None:
            # Keep positions aligned for later stages; an empty stand-in that nothing can resolve against.
            outputs = []
            stages.append(Stage.model_construct(title=folder, summary="", inputs=[], process=["-"], outputs=[], references=[]))
        else:
            stages.append(stage)
        outputs_by_stage.append(outputs)
        found.append((folder, stage))
    return found


def stage_files(files: dict[str, str], folder: str, stage: Stage) -> dict[str, str]:
    """The new CONTEXT.md and references of one stage, replacing what `folder` had. Raises ComposeError
    for wiring that can't run and NotBuilderShaped when an earlier stage it reads can't be read."""
    read = read_stages(files)
    folders = [name for name, _ in read]
    if folder not in folders:
        raise NotBuilderShaped(folder)
    index = folders.index(folder)
    stages = [item or Stage.model_construct(title=name, summary="", inputs=[], process=["-"], outputs=[], references=[])
              for name, item in read]
    stages[index] = stage
    if len({item.file for item in stage.outputs}) != len(stage.outputs):
        raise ComposeError(f"Stage “{stage.title}” has two outputs with the same file name.")
    if len({item.file for item in stage.references}) != len(stage.references):
        raise ComposeError(f"Stage “{stage.title}” has two references with the same name.")
    others = frozenset(other_files(files))
    written = {f"stages/{folder}/CONTEXT.md": render_stage(stages, shared_files(files), folders, index, others)}
    for reference in stage.references:
        written[f"stages/{folder}/references/{reference.file}"] = reference.text.rstrip() + "\n"
    return written


# --- reordering, adding and removing any agent's stages -------------------------------------------
#
# Stage folders are numbered in run order (01-intake, 02-plan), and an agent's own files mention them by
# name: Layer 4 paths (`01-intake/output/...`), routing tables, folder maps. Changing the order renumbers
# the folders, keeping their names, and rewrites every mention, so nothing the owner wrote is lost.


class StagePlan(Strict):
    """One stage in its new place: an existing stage folder, a new stage (`folder` empty), or both (an
    existing stage with new card fields). `stage` None keeps the stage's files as they are."""
    folder: str = Field(default="", pattern=r"^(|\d{2}[-_][a-z0-9][a-z0-9_-]*)$")
    stage: Stage | None = None


def renumbered(folder: str, number: int) -> str:
    """The folder at its new place, keeping its name: 03-spec moved first is 01-spec."""
    return f"{number:02d}-{re.sub(r'^[0-9]{2}[-_]', '', folder)}"


def folder_mention(folder: str) -> str:
    """A stage folder's name where it stands alone, as in `stages/01-intake/` or `01-intake/output/`, and not
    inside a longer name such as 101-intake or 01-intake-notes."""
    return rf"(?<![A-Za-z0-9_-]){re.escape(folder)}(?![A-Za-z0-9_-])"


def restructure(files: dict[str, str], plan: list[StagePlan]) -> tuple[dict[str, str], dict[str, str]]:
    """The agent's text files after putting its stages in `plan`'s order, and which folder each kept stage
    moves to ({old: new}; a stage folder not in it is removed). Stages without new fields keep their text,
    with only their folder mentions updated; ones with fields are rendered like the cards. Raises
    ComposeError for a plan that can't be saved."""
    if not plan:
        raise ComposeError("An agent needs at least one stage.")
    if len(plan) > 20:
        raise ComposeError("An agent can have at most 20 stages.")
    readable = dict(read_stages(files))
    kept = [item.folder for item in plan if item.folder]
    if len(set(kept)) != len(kept):
        raise ComposeError("A stage is in the list twice.")
    for item in plan:
        if item.folder and item.folder not in readable:
            raise ComposeError(f"This agent has no stage folder {item.folder}.")
        if not item.folder and item.stage is None:
            raise ComposeError("A new stage needs a name, steps and an output.")
        if item.folder and item.stage is not None and readable[item.folder] is None:
            raise ComposeError(f"Stage {item.folder} can't be changed as a card. Edit its CONTEXT.md instead.")
    new_folders = []
    for number, item in enumerate(plan, start=1):
        if item.folder:
            new_folders.append(renumbered(item.folder, number))
        else:
            new_folders.append(f"{number:02d}-{stage_slug(item.stage.title)}")
    moves = {item.folder: new for item, new in zip(plan, new_folders) if item.folder}
    old_folders = list(readable)

    def renamed(text: str) -> str:
        # Through placeholders, so 01-a becoming 02-a and 02-b becoming 01-b don't overwrite each other. A
        # removed stage's mentions keep its old name.
        for index, old in enumerate(old_folders):
            text = re.sub(folder_mention(old), f"\x00{index}\x00", text)
        for index, old in enumerate(old_folders):
            text = text.replace(f"\x00{index}\x00", moves.get(old, old))
        return text

    with_fields = {moves[item.folder] for item in plan if item.folder and item.stage is not None}
    texts: dict[str, str] = {}
    for path, text in files.items():
        if path.startswith("stages/") and path.count("/") >= 2:
            old = path.split("/")[1]
            if old not in moves:
                continue
            new_path = f"stages/{moves[old]}/" + path.split("/", 2)[2]
            # An edited stage's references are replaced as a set: ones the owner removed go.
            if moves[old] in with_fields and new_path.startswith(f"stages/{moves[old]}/references/"):
                continue
            text = renamed(text)
            if new_path == f"stages/{moves[old]}/CONTEXT.md":
                # The contract's heading carries the stage's number: "# Stage 03: Spec" moved second is 02.
                text = re.sub(r"\A# Stage [0-9]{2}:", f"# Stage {moves[old][:2]}:", text)
            texts[new_path] = text
        else:
            texts[path] = renamed(text)

    shared = shared_files(texts)
    others = frozenset(other_files(texts))
    stages = [item.stage or Stage.model_construct(title=folder, summary="", inputs=[], process=["-"], outputs=[], references=[])
              for item, folder in zip(plan, new_folders)]
    for index, (item, folder) in enumerate(zip(plan, new_folders)):
        stage = item.stage
        if stage is None:
            continue
        if len({output.file for output in stage.outputs}) != len(stage.outputs):
            raise ComposeError(f"Stage “{stage.title}” has two outputs with the same file name.")
        if len({reference.file for reference in stage.references}) != len(stage.references):
            raise ComposeError(f"Stage “{stage.title}” has two references with the same name.")
        rendered = render_stage(stages, shared, new_folders, index, others)
        path = f"stages/{folder}/CONTEXT.md"
        before = texts.get(path)
        # Unchanged apart from where it now sits: keep the owner's text (and its output folder's spelling).
        if before is None or before.replace(f"`{folder}/output/", "`output/") != rendered:
            texts[path] = rendered
        for reference in stage.references:
            texts[f"stages/{folder}/references/{reference.file}"] = reference.text.rstrip() + "\n"
    return texts, moves
