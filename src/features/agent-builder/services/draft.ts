// The agent builder's draft: what the owner has written for each ICM layer, kept in the browser until it
// is saved. `toSpec` turns it into what the server's agent builder takes (server/src/features/icm/compose.py
// AgentSpec), which writes the actual files.
//
// Stages, outputs and files have stable ids. A Layer 4 input names the stage and output it reads by id,
// so moving a stage card never rewires an input; it can only leave one reading a stage that now comes
// later, which `wiringProblems` reports on that card until it is fixed.

// The same rule the server uses for an agent's folder name (features/icm/validator.py NAME).
export const AGENT_NAME = /^[a-z0-9][a-z0-9-]{0,63}$/;

export type OutputKind = "md" | "csv" | "json" | "txt";
export const OUTPUT_KINDS: { kind: OutputKind; label: string }[] = [
  { kind: "md", label: "Markdown" },
  { kind: "csv", label: "CSV table" },
  { kind: "json", label: "JSON" },
  { kind: "txt", label: "Plain text" },
];

export type InputLayer = "user" | "3" | "4";

export type FileDraft = { id: string; name: string; text: string };

export type InputDraft = {
  id: string;
  layer: InputLayer;
  what: string;
  why: string;
  // Layer 3: the id of a shared file, of one of this stage's references, or of one of the agent's other
  // files (`others`).
  file: string;
  // Layer 4: the ids of the earlier stage and of its output.
  fromStage: string;
  fromOutput: string;
};

// `file` and `format` are kept from a saved agent whose names don't follow the builder's pattern (a
// Catalogue agent's "Findings" written as findings.md with "Short sections with tables"), so editing a
// stage never renames its outputs. New outputs have neither: the name comes from the artifact.
export type OutputDraft = { id: string; artifact: string; kind: OutputKind; file?: string; format?: string };

export type StageDraft = {
  id: string;
  title: string;
  summary: string;
  inputs: InputDraft[];
  process: string[];
  outputs: OutputDraft[];
  references: FileDraft[];
  // A saved agent's stage the cards can't show exactly (it writes a folder, say): the path of its
  // CONTEXT.md, which is edited as a file instead. Such a stage can be moved, but its fields aren't edited.
  asFile?: string;
  // A saved agent's stage: its folder as saved (01-intake). Moving the stage renumbers it, keeping the
  // name; a new stage has none and gets one from its title.
  folder?: string;
};

export type AgentDraft = {
  title: string;
  // Empty until the owner edits it: the name then follows the title.
  name: string;
  // Also the opening line of AGENTS.md and SKILL.md: the agent is described once.
  description: string;
  overview: string;
  shared: FileDraft[];
  stages: StageDraft[];
  // A saved agent's other files a stage can read, by path (`resources/platforms.md`): `name` is the path.
  others?: FileDraft[];
};

let lastId = 0;

/** A new id, unique within this page (and unlike any id a restored draft already holds). */
export function newId(prefix: string) {
  lastId += 1;
  return `${prefix}${Date.now().toString(36)}${lastId}`;
}

/** Lowercase words joined by hyphens: "Weekly Sales!" becomes "weekly-sales". */
export function slugify(text: string, maxLength = 63) {
  return text.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+/, "").slice(0, maxLength).replace(/-+$/, "");
}

/** The agent's folder name: what the owner typed, else made from the title. */
export function agentName(draft: AgentDraft) {
  if (draft.name.trim()) return draft.name.trim();
  return slugify(draft.title);
}

export function emptyOutput(): OutputDraft {
  return { id: newId("o"), artifact: "", kind: "md" };
}

export function emptyInput(layer: InputLayer): InputDraft {
  return { id: newId("i"), layer, what: "", why: "", file: "", fromStage: "", fromOutput: "" };
}

export function emptyFile(): FileDraft {
  return { id: newId("f"), name: "", text: "" };
}

export function emptyStage(title = ""): StageDraft {
  return { id: newId("s"), title, summary: "", inputs: [], process: [""], outputs: [emptyOutput()], references: [] };
}

export function emptyDraft(): AgentDraft {
  return { title: "", name: "", description: "", overview: "", shared: [], stages: [emptyStage()] };
}

/** The stages with the one at `from` moved to position `to` (both counted from 0). */
export function moveStage(stages: StageDraft[], from: number, to: number) {
  if (from < 0 || from >= stages.length || to < 0 || to >= stages.length || from === to) return stages;
  const moved = [...stages];
  const [stage] = moved.splice(from, 1);
  moved.splice(to, 0, stage);
  return moved;
}

/**
 * The stages without stage `id`. Inputs that read it are kept but left without a source, so the owner
 * sees what lost its source instead of it quietly vanishing.
 */
export function removeStage(stages: StageDraft[], id: string) {
  return stages.filter((stage) => stage.id !== id).map((stage) => ({
    ...stage,
    inputs: stage.inputs.map((input) => {
      if (input.layer === "4" && input.fromStage === id) return { ...input, fromStage: "", fromOutput: "" };
      return input;
    }),
  }));
}

/** Where a stage writes an output: its file name, made from the artifact's name and kind. */
export function outputFile(output: OutputDraft, position: number) {
  // A kept name follows only a change of format.
  if (output.file) return output.file.replace(/\.[a-z]+$/, `.${output.kind}`);
  let base = slugify(output.artifact, 58);
  if (!base) base = `output-${position + 1}`;
  return `${base}.${output.kind}`;
}

/** A reference or shared file's name on disk: made from what the owner called it, always .md. */
export function referenceFile(file: FileDraft, position: number) {
  let base = slugify(file.name.replace(/\.md$/i, ""), 60);
  if (!base) base = `file-${position + 1}`;
  return `${base}.md`;
}

/** The folder each stage gets, in order: 01-collect, 02-analyse ... (the server makes the same). */
export function stageFolder(stage: StageDraft, position: number) {
  const number = String(position + 1).padStart(2, "0");
  // A saved stage keeps its folder's name in a new place, as the server renumbers it (01-spec).
  if (stage.folder) return `${number}-${stage.folder.replace(/^\d{2}[-_]/, "")}`;
  let slug = slugify(stage.title, 40);
  if (!slug) slug = "stage";
  return `${number}-${slug}`;
}

function hasDuplicates(names: string[]) {
  return new Set(names).size !== names.length;
}

/** The Format cell: a kept description while the file keeps its format, else the format's name. */
function outputFormat(output: OutputDraft) {
  if (output.format && output.file?.endsWith(`.${output.kind}`)) return output.format;
  return OUTPUT_KINDS.find((item) => item.kind === output.kind)?.label ?? "";
}

export type Problem = { stage: string; message: string };

/** What would stop the agent from running, per stage, in words for the owner. Empty when it can be saved. */
export function wiringProblems(draft: AgentDraft): Problem[] {
  const problems: Problem[] = [];
  const position = new Map(draft.stages.map((stage, index) => [stage.id, index]));
  draft.stages.forEach((stage, index) => {
    // Edited as a file, so there is nothing on its card to check.
    if (stage.asFile) return;
    const add = (message: string) => problems.push({ stage: stage.id, message });
    if (!stage.title.trim()) add("Give this stage a name.");
    if (!stage.process.some((step) => step.trim())) add("Write at least one step in the process.");
    if (!stage.outputs.some((output) => output.artifact.trim())) add("Name at least one output.");
    const outputs = stage.outputs.filter((output) => output.artifact.trim());
    if (hasDuplicates(outputs.map(outputFile))) add("Two outputs would get the same file name. Rename one.");
    if (hasDuplicates(stage.references.map(referenceFile))) add("Two references have the same name. Rename one.");
    for (const input of stage.inputs) {
      if (input.layer === "user" && !input.what.trim()) add("Say what the owner gives for each “from you” input.");
      if (input.layer === "3") {
        const known = [...draft.shared, ...stage.references, ...(draft.others ?? [])].some((file) => file.id === input.file);
        if (!known) add("A reference input has no file chosen.");
      }
      if (input.layer === "4") {
        const from = position.get(input.fromStage);
        if (from === undefined) {
          add("An input reads an earlier stage, but none is chosen.");
        } else if (from >= index) {
          add(`Reads “${draft.stages[from].title || "a stage"}”, which now comes after it. Move this stage later, or change that input.`);
        } else if (!draft.stages[from].outputs.some((output) => output.id === input.fromOutput)) {
          add("An input reads an output that its stage no longer has.");
        }
      }
    }
  });
  return problems;
}

export type Identity = { title: string; name: string; description: string };

const MISSING_DESCRIPTION = "Describe what the agent does and when to use it.";
const MISSING_STAGES = "Add at least one stage.";

/** Problems with an agent's name, folder name and description, in words for the owner. */
export function identityProblems(identity: Identity): string[] {
  const problems = nameProblems(identity);
  if (!identity.description.trim()) problems.push(MISSING_DESCRIPTION);
  return problems;
}

/** The agent name and folder name: the only parts an agent can never be saved without, even as a Draft. */
export function nameProblems(identity: Identity): string[] {
  const problems: string[] = [];
  const folder = identity.name.trim() || slugify(identity.title);
  if (!identity.title.trim()) problems.push("Give the agent a name.");
  if (!AGENT_NAME.test(folder)) problems.push("The folder name can only use lowercase letters, numbers and hyphens.");
  // /agents/new is the builder itself, so an agent called "new" couldn't open its page.
  if (folder === "new") problems.push("“new” is reserved. Choose another folder name.");
  return problems;
}

/**
 * What a Draft still needs before it is Ready: the parts the new-agent window lets the owner skip. Mula
 * saves an agent with these missing as a Draft, which can't be added to a project until they're filled in.
 */
export function missingParts(draft: AgentDraft): string[] {
  const missing: string[] = [];
  if (!draft.description.trim()) missing.push(MISSING_DESCRIPTION);
  if (draft.stages.length === 0) missing.push(MISSING_STAGES);
  return missing;
}

/** Problems that stop a Draft from being saved at all: the names, and shared files that clash. */
export function draftProblems(draft: AgentDraft): string[] {
  return [...nameProblems(draft), ...sharedProblems(draft)];
}

/** Problems with the agent as a whole (identity, stages, shared files), in words for the owner. */
export function basicsProblems(draft: AgentDraft): string[] {
  const problems = identityProblems(draft);
  if (draft.stages.length === 0) problems.push(MISSING_STAGES);
  return [...problems, ...sharedProblems(draft)];
}

/** Problems with the shared files alone (Layer 3), so the Shared files sector can flag them. */
export function sharedProblems(draft: AgentDraft): string[] {
  if (hasDuplicates(draft.shared.map(referenceFile))) return ["Two shared files have the same name. Rename one."];
  return [];
}

/** The files a new agent will have, before the server has previewed them (no contents yet). */
export function plannedPaths(draft: AgentDraft): string[] {
  const paths = ["SKILL.md", "AGENTS.md", "CLAUDE.md", "CONTEXT.md"];
  draft.shared.forEach((file, index) => paths.push(`shared/${referenceFile(file, index)}`));
  draft.stages.forEach((stage, index) => {
    const folder = stageFolder(stage, index);
    paths.push(`stages/${folder}/CONTEXT.md`);
    stage.references.forEach((file, at) => paths.push(`stages/${folder}/references/${referenceFile(file, at)}`));
  });
  return paths;
}

type SpecFile = { file: string; text: string };

/** The draft as the server's AgentSpec. Ids become positions and file names; blank rows are left out. */
export function toSpec(draft: AgentDraft) {
  const position = new Map(draft.stages.map((stage, index) => [stage.id, index]));
  const sharedFiles = new Map(draft.shared.map((file, index) => [file.id, referenceFile(file, index)]));
  const otherFiles = new Map((draft.others ?? []).map((file) => [file.id, file.name]));
  const shared: SpecFile[] = draft.shared.map((file, index) => ({ file: referenceFile(file, index), text: file.text }));
  const stages = draft.stages.map((stage) => {
    const ownFiles = new Map(stage.references.map((file, index) => [file.id, referenceFile(file, index)]));
    const outputs = stage.outputs.filter((output) => output.artifact.trim());
    const inputs = stage.inputs.map((input) => {
      const base = { layer: input.layer, what: input.what, why: input.why };
      if (input.layer === "3") {
        if (sharedFiles.has(input.file)) return { ...base, source: "shared", file: sharedFiles.get(input.file) ?? "" };
        if (otherFiles.has(input.file)) return { ...base, source: "agent", file: otherFiles.get(input.file) ?? "" };
        return { ...base, source: "stage", file: ownFiles.get(input.file) ?? "" };
      }
      if (input.layer === "4") {
        const from = position.get(input.fromStage) ?? -1;
        let output = -1;
        if (from >= 0) output = draft.stages[from].outputs.filter((item) => item.artifact.trim()).findIndex((item) => item.id === input.fromOutput);
        return { ...base, stage: from, output };
      }
      return base;
    });
    return {
      title: stage.title.trim(),
      summary: stage.summary,
      inputs,
      process: stage.process.filter((step) => step.trim()),
      outputs: outputs.map((output, index) => ({
        artifact: output.artifact.trim(), file: outputFile(output, index),
        format: outputFormat(output),
      })),
      references: stage.references.map((file, index) => ({ file: referenceFile(file, index), text: file.text })),
    };
  });
  return {
    name: agentName(draft), title: draft.title.trim(), description: draft.description.trim(),
    // No purpose: the server opens AGENTS.md and SKILL.md with the description (compose.intro).
    overview: draft.overview, shared, stages,
  };
}

export type AgentSpec = ReturnType<typeof toSpec>;

// --- keeping the draft between visits ---------------------------------------------------------------

export const DRAFT_KEY = "mula.agent-builder.draft";

const text = (value: unknown) => typeof value === "string";
const list = (value: unknown, check: (item: Record<string, unknown>) => boolean) =>
  Array.isArray(value) && value.every((item) => typeof item === "object" && item !== null && check(item));
const isFile = (item: Record<string, unknown>) => text(item.id) && text(item.name) && text(item.text);
const isOutput = (item: Record<string, unknown>) =>
  text(item.id) && text(item.artifact) && OUTPUT_KINDS.some((kind) => kind.kind === item.kind)
  && (item.file === undefined || text(item.file)) && (item.format === undefined || text(item.format));
const isInput = (item: Record<string, unknown>) =>
  text(item.id) && ["user", "3", "4"].includes(item.layer as string) && text(item.what) && text(item.why)
  && text(item.file) && text(item.fromStage) && text(item.fromOutput);
const isStage = (item: Record<string, unknown>) =>
  text(item.id) && text(item.title) && text(item.summary) && list(item.inputs, isInput)
  && Array.isArray(item.process) && item.process.every(text) && list(item.outputs, isOutput) && list(item.references, isFile);

/**
 * A draft saved earlier in this browser, or null when there is none or it doesn't have the shape this
 * page writes (an older version of the page, or edited by hand): the page then starts empty.
 */
export function restoreDraft(raw: string | null): AgentDraft | null {
  if (!raw) return null;
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null) return null;
  const draft = value as Record<string, unknown>;
  const fields = ["title", "name", "description", "overview"].every((key) => text(draft[key]));
  if (!fields || !list(draft.shared, isFile) || !list(draft.stages, isStage)) return null;
  return draft as AgentDraft;
}

// --- editing a saved agent ---------------------------------------------------------------------------

/** A saved agent's fields as the server sends them (compose.AgentSpec, every field filled in). */
export type SavedSpec = {
  name: string; title: string; description: string; overview: string;
  shared: { file: string; text: string }[];
  stages: {
    title: string; summary: string;
    inputs: { layer: InputLayer; what: string; why: string; source: string; file: string; stage: number; output: number }[];
    process: string[];
    outputs: { artifact: string; file: string; format: string }[];
    references: { file: string; text: string }[];
  }[];
};

function fileDraft(file: { file: string; text: string }): FileDraft {
  return { id: newId("f"), name: file.file.replace(/\.md$/, ""), text: file.text };
}

type SavedStage = SavedSpec["stages"][number];

/** One of the agent's other files, offered by its path; `name` keeps the whole path. */
function otherDraft(path: string): FileDraft {
  return { id: newId("a"), name: path, text: "" };
}

/** A stage the cards can't show: a card that opens its CONTEXT.md. Kept so positions stay aligned. */
function fileStage(folder: string): StageDraft {
  return { id: newId("s"), title: folder, summary: "", inputs: [], process: [], outputs: [], references: [], asFile: `stages/${folder}/CONTEXT.md`, folder };
}

/**
 * The stages in their new order as the server's plan (PUT /agents/<name>/stages): each saved stage by its
 * folder, a new one without; a stage kept as a file goes without fields, so its text stays as it is.
 */
export function stagePlan(draft: AgentDraft) {
  const specs = toSpec(draft).stages;
  return draft.stages.map((stage, index) => {
    let fields: (typeof specs)[number] | null = specs[index];
    if (stage.asFile) fields = null;
    return { folder: stage.folder ?? "", stage: fields };
  });
}

/**
 * Saved stages as drafts with new ids, in order. With `keepNames` each output keeps its saved file name
 * and format text (one stage at a time, any agent); without, names must come out of the artifact as the
 * builder makes them, else null.
 */
function draftStages(saved: (SavedStage | null)[], shared: FileDraft[], savedShared: { file: string }[], keepNames: boolean,
  others: FileDraft[] = [], folders: string[] = []): StageDraft[] | null {
  const stages: StageDraft[] = [];
  for (const [position, stage] of saved.entries()) {
    // A stage the cards can't show still takes its place, so later stages' Layer 4 positions line up.
    if (stage === null) {
      stages.push(fileStage(folders[position] ?? ""));
      continue;
    }
    const outputs: OutputDraft[] = [];
    for (const [index, output] of stage.outputs.entries()) {
      const kind = OUTPUT_KINDS.find((item) => output.file.endsWith(`.${item.kind}`));
      if (!kind) return null;
      const draft: OutputDraft = { id: newId("o"), artifact: output.artifact, kind: kind.kind };
      if (keepNames) {
        draft.file = output.file;
        draft.format = output.format;
      } else if (output.format !== kind.label || outputFile(draft, index) !== output.file) {
        return null;
      }
      outputs.push(draft);
    }
    const references = stage.references.map(fileDraft);
    const inputs = stage.inputs.map((input) => {
      const draft = { ...emptyInput(input.layer), what: input.what, why: input.why };
      if (input.layer === "3") {
        let pool = references;
        let files: { file: string }[] = stage.references;
        if (input.source === "shared") {
          pool = shared;
          files = savedShared;
        }
        if (input.source === "agent") {
          pool = others;
          files = others.map((file) => ({ file: file.name }));
        }
        draft.file = pool[files.findIndex((file) => file.file === input.file)]?.id ?? "";
      }
      if (input.layer === "4") {
        // Earlier stages are already drafted, so their ids are known.
        const from = stages[input.stage];
        draft.fromStage = from?.id ?? "";
        draft.fromOutput = from?.outputs[input.output]?.id ?? "";
      }
      return draft;
    });
    const drafted: StageDraft = { id: newId("s"), title: stage.title, summary: stage.summary, inputs, process: stage.process, outputs, references };
    if (folders[position]) drafted.folder = folders[position];
    stages.push(drafted);
  }
  const names = (files: FileDraft[]) => files.map(referenceFile).join("/");
  for (const [index, stage] of stages.entries()) {
    const before = saved[index];
    if (before !== null && names(stage.references) !== before.references.map((file) => file.file).join("/")) return null;
  }
  return stages;
}

/**
 * A saved agent as a draft the whole-agent editor can change (reorder, add, delete stages), with new ids.
 * Null when the draft would save different file names than the agent has (an output called "Digest" saved
 * as weekly.md, say), so the dashboard never renames a file the owner didn't touch.
 */
export function fromSpec(spec: SavedSpec): AgentDraft | null {
  const shared = spec.shared.map(fileDraft);
  if (shared.map(referenceFile).join("/") !== spec.shared.map((file) => file.file).join("/")) return null;
  const stages = draftStages(spec.stages, shared, spec.shared, false);
  if (!stages) return null;
  return { title: spec.title, name: spec.name, description: spec.description, overview: spec.overview, shared, stages };
}

/**
 * Any agent's stages, to configure one at a time: outputs keep their saved names. A stage the server
 * couldn't read as a card (`stage` null) becomes a card that opens its file. `savedShared` (shared/<file>,
 * edited in the Shared files list) and `otherPaths` (the agent's other files) are offered as Layer 3 inputs. Null if a reference name
 * wouldn't survive. Only the stages and the files are filled in; the rest of the draft is unused.
 */
export function fromStages(saved: { folder: string; stage: SavedStage | null }[], savedShared: { file: string; text: string }[], otherPaths: string[] = []): AgentDraft | null {
  const shared = savedShared.map(fileDraft);
  const others = otherPaths.map(otherDraft);
  const stages = draftStages(saved.map((item) => item.stage), shared, savedShared, true, others, saved.map((item) => item.folder));
  if (!stages) return null;
  return { title: "", name: "", description: "", overview: "", shared, stages, others };
}

/**
 * Whether to show the routing overview box. CONTEXT.md's task table already lists the stages in folder
 * order, so new agents don't need one; the box stays only for an agent that already has an overview
 * (saved, or in a restored draft), so that text can still be edited or cleared and the agent's files
 * still round-trip exactly.
 */
export function showsOverview(saved: AgentDraft | null, draft: AgentDraft) {
  if (saved && saved.overview.trim()) return true;
  return draft.overview.trim() !== "";
}
