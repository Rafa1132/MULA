# Workspace Format

How a Mula workspace is laid out. This is the canonical source for the format. The general ICM patterns it builds on live in `references/icm-conventions.md` and `references/icm-conventions-2.md`; this file only says where Mula differs.

## One Workspace, One Skill

A workspace is one ICM workflow packaged as a Claude Code skill in `.claude/skills/[workspace-name]/`. It is the factory: set up once, used for many runs.

```
[workspace-name]/
├── AGENTS.md                (Layer 0: where am I? folder map, triggers, routing, what to load)
├── CLAUDE.md                (Layer 0 for Claude: the one line "@AGENTS.md")
├── CONTEXT.md               (Layer 1: where do I go? task routing and shared resources)
├── SKILL.md                 (frontmatter that makes the folder a Claude Code skill; points to AGENTS.md)
├── setup/
│   └── questionnaire.md     (one-time setup; fills {{PLACEHOLDERS}})
├── shared/                  (Layer 3: facts and rules used by several stages)
├── skills/                  (optional: bundled skills, each with a SKILL.md)
└── stages/
    ├── 01-[name]/
    │   ├── CONTEXT.md       (Layer 2: the stage contract)
    │   └── references/      (Layer 3: rules for this stage only)
    └── 02-[name]/
        └── ...
```

Layers 0 and 1 are the files plain ICM uses: Layer 0 at the top of the workspace and `CONTEXT.md` beside it. Layer 0 is written once, as `AGENTS.md`, the name Codex and ChatGPT read; `CLAUDE.md` holds only `@AGENTS.md`, so Claude reads the same file (the project's own Layer 0 works the same way). `SKILL.md` adds nothing to the layers: Mula needs it to find the workspace (its frontmatter gives the name and description), and Claude Code loads the workspace as a skill through it. It only says to start at `AGENTS.md`.

## Runs Live Outside the Workspace

Each chat with a workspace is one run. Mula gives every run its own folder in the project:

```
icm/[workspace-name]/[run-slug]/
├── 01-[name]/output/
└── 02-[name]/output/
```

The workspace folder never holds run output. This keeps the factory clean, and a workspace can be copied to another project or saved to the inventory without carrying anyone's work.

The chat tells Claude which run folder is its own. Write stage outputs only there.

## SKILL.md

Starts with frontmatter:

```
---
name: [workspace-name]
description: [One or two sentences: what this workspace produces, and when to use it.]
---
```

- `name`: lowercase letters, digits and hyphens, at most 64 characters, the same as the folder name.
- `description`: at most 1024 characters. Say what it produces and when to use it.

Then a short body: one sentence of purpose and where to start (`AGENTS.md`, then `CONTEXT.md`). Use `references/templates/skill-template.md`.

## AGENTS.md and CLAUDE.md (Layer 0)

Under 50 lines, and it routes without describing: a one-sentence purpose with a `Last updated:` date, the folder map, Runs, a Triggers table (`setup`, `status`), a Routing table (task to stage CONTEXT.md), a What to Load table, and the workspace's naming conventions. Rules, tone and examples belong in references. Use `references/templates/workspace-agents-template.md` and save it as `AGENTS.md`. `CLAUDE.md` is the single line `@AGENTS.md`.

## CONTEXT.md (Layer 1)

Routing only, with a `Last updated:` date: a Task Routing table (task, stage CONTEXT.md, what the stage does) and a Shared Resources table. Use `references/templates/workspace-context-template.md`.

## Stage Contracts: the Layer Column

Every stage CONTEXT.md has Inputs, Process and Outputs, and optionally Checkpoints and Audit (see Patterns 1, 11 and 12 in the conventions). The Inputs table has a Layer column first. The layer says where a path starts:

| Layer | Meaning | Path is relative to | Example |
|-------|---------|---------------------|---------|
| `3` | Reference material, the factory | the workspace folder | `stages/02-analyse/references/rules.md`, `shared/identity.md` |
| `4` | Working artifacts from this run | the run folder | `01-collect/output/[run-slug]-data.md` |
| `user` | Something the owner gives in the chat | (none) | `(conversation)` |

Rules:

- A Layer 4 input must come from an earlier stage's `output/`. Stages never read later stages.
- Every Outputs location is inside the stage's own `output/` folder, written either `output/[file]` or `[this-stage]/output/[file]`.
- Square brackets mark a part that changes per run, such as `[run-slug]`.
- Paths are written in backticks. No absolute paths, no `..`.

Use `references/templates/stage-context-template.md`.

## Triggers

| Keyword | Action |
|---------|--------|
| `setup` | Read `setup/questionnaire.md`, ask every question in one pass, replace the placeholders, and check that none remain |
| `status` | For each stage, look in this run's `[stage]/output/`. Files other than `.gitkeep` mean COMPLETE, otherwise PENDING. Show the ASCII pipeline |

## Limits Mula Checks

Mula's validator runs whenever a workspace is listed, uploaded or saved. A workspace with errors stays a Draft; with none it is Ready:

- Errors stop it: a bad `SKILL.md` frontmatter, a stage without Inputs, Process or Outputs, an input with no Layer, a missing Layer 3 file, a Layer 4 input from a later stage, an output outside the stage's `output/`, a path that escapes its folder, a symbolic link, a placeholder with no question or a question with no placeholder, a conditional block that does not wrap whole sections.
- Warnings are shown: a missing `CLAUDE.md`, `AGENTS.md` or top-level `CONTEXT.md`, a `CLAUDE.md` that is neither `@AGENTS.md` nor the same as `AGENTS.md`, AGENTS.md over 50 lines, CONTEXT.md over 80 lines, a reference file over 200 lines, names that are not lowercase-with-hyphens, em dashes, a stage that does not read the stage before it.
- Uploaded workspaces may only contain text files (`.md`, `.txt`, `.json`, `.csv`, `.yaml`, `.yml`).
