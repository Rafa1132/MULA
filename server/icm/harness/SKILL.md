---
name: harness
description: Mula's built-in harness for building and editing a workspace (an ICM workflow packaged as a skill) through five stages from discovery to validation. Mula opens it for a workspace's build or edit chat; it is not a workspace itself.
---

# Workspace Harness

Turns a description of a repeatable job into a complete workspace: stages, contracts, references and a setup questionnaire, written straight into the workspace's folder. Adapted from the ICM workspace-builder by Jake Van Clief.

## Folder Map

```
.mula/harness/
├── SKILL.md                      (you are here)
├── setup/questionnaire.md        (four questions about the job to build for)
├── references/
│   ├── workspace-format.md       (the workspace format: canonical)
│   ├── icm-conventions.md        (the ICM patterns 1-7, from the ICM repository)
│   ├── icm-conventions-2.md      (patterns 8-15 and the quality guardrails, continued)
│   ├── placeholder-syntax.md     (how {{VARIABLES}} work, from the ICM repository)
│   └── templates/                (SKILL.md, stage CONTEXT.md and questionnaire templates)
└── stages/
    ├── 01-discovery/             (understand the job)
    ├── 02-mapping/               (write the stage contracts)
    ├── 03-scaffolding/           (write the workspace's files)
    ├── 04-questionnaire-design/  (write its setup questionnaire)
    └── 05-validation/            (check the workspace and fix it)
```

## Where You Write

The chat names two folders. The **workspace folder** (`.claude/skills/[workspace]/`) is what you build or edit. The **build folder** holds your notes: every stage output goes there, under `[stage]/output/`. Write nowhere else, and never into this harness.

## Build or Edit

| The workspace folder has | Mode | Do |
|--------------------------|------|----|
| Only `SKILL.md`, no `stages/` | Build | Run stages 01 to 05 in order |
| A `stages/` folder | Edit | Read the workspace, ask what to change, write the change into `01-discovery/output/job-map.md`, run only the stages the change needs, and always finish with 05 |

The workspace's name and description come from the owner. Keep both.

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

## Stage Handoffs

Each stage writes its notes to its own `output/` folder in the build folder. The next stage reads from there. If the owner edits a note, the next stage uses the edited version.
