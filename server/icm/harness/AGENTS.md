# Workspace Harness

Turns a description of a repeatable job into a complete workspace: stages, contracts, references and a setup questionnaire, written straight into the workspace's folder. Adapted from the ICM workspace-builder by Jake Van Clief. Last updated: 2026-11-30

## Folder Map

```
.mula/harness/
├── AGENTS.md, CLAUDE.md          (you are here: Layer 0; CLAUDE.md is @AGENTS.md)
├── CONTEXT.md                    (Layer 1: build or edit, task routing)
├── SKILL.md                      (makes the harness a skill; points here)
├── setup/questionnaire.md        (the Product, the Factory, the Process, and three more)
├── references/                   (workspace format, ICM conventions, placeholder syntax, templates)
└── stages/                      (01-discovery to 05-validation: see Routing)
```

## Where You Write

The chat names two folders. The **workspace folder** (`.claude/skills/[workspace]/`) is what you build or edit. The **build folder** holds your notes: every stage output goes there, under `[stage]/output/`. Write nowhere else, and never into this harness. Each stage reads the earlier stages' notes from the build folder, including any edits the owner made.

## Triggers

| Keyword | Action |
|---------|--------|
| `setup` | Ask the questions in `setup/questionnaire.md`, then start Stage 01 |
| `status` | Show which of the five stages in the build folder are COMPLETE or PENDING |

## Routing

| Task | Go To |
|------|-------|
| Understand the job | `stages/01-discovery/CONTEXT.md` |
| Formalize stage contracts | `stages/02-mapping/CONTEXT.md` |
| Write the workspace's files | `stages/03-scaffolding/CONTEXT.md` |
| Design the setup questionnaire | `stages/04-questionnaire-design/CONTEXT.md` |
| Check and fix the workspace | `stages/05-validation/CONTEXT.md` |

## What to Load

| Task | Load These | Do NOT Load |
|------|-----------|-------------|
| Discovery | `references/workspace-format.md` | templates, later stages |
| Mapping | `01-discovery/output/`, `references/workspace-format.md`, conventions Patterns 1 and 3 | templates |
| Scaffolding | `02-mapping/output/`, `references/templates/`, `references/placeholder-syntax.md` | stage 01 notes beyond the sections named |
| Questionnaire | `01-discovery/output/`, the workspace folder, the questionnaire template | stage 02 |
| Validation | the workspace folder, `references/workspace-format.md` | stages 01 and 02 |
