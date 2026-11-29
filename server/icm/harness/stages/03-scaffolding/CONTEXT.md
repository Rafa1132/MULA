# Stage 03: Scaffolding

Write every file of the workspace straight into the workspace folder.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `02-mapping/output/stage-contracts.md` | Full file | The contracts to turn into files |
| 4 | Discovery | `01-discovery/output/job-map.md` | Shared context and setup variables | What goes in `shared/` and which placeholders exist |
| user | Workspace | `(the workspace folder named in this chat)` | Entire folder | Where the files go; keep its name and description |
| 3 | Template | `references/templates/skill-template.md` | Full file | The workspace's SKILL.md |
| 3 | Template | `references/templates/stage-context-template.md` | Full file | Each stage CONTEXT.md |
| 3 | Syntax | `references/placeholder-syntax.md` | Full file | How to write placeholders |

## Process

1. Read the contracts.
2. Rewrite the workspace's `SKILL.md` from the template. Keep the frontmatter `name` and `description` the owner gave (in Build mode the file is only a draft note); fill the folder map, Runs, Triggers, Routing, What to Load and Stage Handoffs.
3. Create `stages/[NN-name]/CONTEXT.md` for every stage from the template, filled from its contract. Layer 3 paths start at the workspace folder; Layer 4 paths start at the run folder; every output goes in `output/`.
4. Keep Checkpoints for stages that make creative choices, and Audit tables for stages that write or build. Delete those sections where they do not apply.
5. Create the reference files each stage needs under `stages/[NN-name]/references/`, and cross-stage files under `shared/`. Put `{{PLACEHOLDER}}` variables where owner-specific content goes.
6. Do not create `output/` folders inside the workspace: runs live outside it.
7. In Edit mode, change only what the job map's change needs. Before replacing an existing file, show the owner what changes.
8. Run the audit checks below, fix what fails, then list every file written in the scaffold log.

## Audit

| Check | Pass Condition |
|-------|---------------|
| Structure | `SKILL.md` and every stage's `CONTEXT.md` exist in the workspace folder |
| Contract fidelity | Every stage CONTEXT.md matches its Stage 02 contract |
| Layers | Every input row has a Layer, and every Layer 3 file exists |
| Placeholders | All use `{{SCREAMING_SNAKE_CASE}}` |
| Size | No CONTEXT.md or SKILL.md over 80 lines, no reference over 200 lines |
| Naming | Folders and files are lowercase-with-hyphens; stages are `01-`, `02-` |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Scaffold log | `output/scaffold-log.md` | Every file written or changed in the workspace folder, one line each |
