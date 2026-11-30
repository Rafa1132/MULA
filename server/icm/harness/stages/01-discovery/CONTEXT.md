# Stage 01: Discovery

Understand the job the workspace will do, through conversation with the owner. In Edit mode, start from the workspace as it is and the change the owner wants.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| user | Owner | `(conversation)` | Setup answers and the full job description | The job to build a workspace for |
| user | Workspace | `(the workspace folder named in this chat)` | `SKILL.md`, and every stage in Edit mode | The name and description to keep; what exists already |
| 3 | Reference | `references/workspace-format.md` | "One Workspace, One Skill" and "Runs Live Outside the Workspace" | Know the shape the workspace will take |

## Process

1. Make sure you have the Product (what one run hands over), the Factory (what stays the same every run) and the Process (the steps done by hand today). Do not design stages until all three are answered; if the owner asks to skip ahead, say the stages can't be drawn without them and ask only for what is missing.
2. Start from the shape of the job's archetype (setup Q1), then find the distinct stages: natural handoff points where the owner might want to review or edit before going on. One stage, one job. A first workspace has 2 or 3 stages; more come later, once real runs show they are needed.
3. For each stage, ask what goes in (owner input or an earlier stage's output), what comes out (one named artifact), and what Claude needs to know at that stage (rules, examples, constraints).
4. Sort the Factory: rules for one stage go in that stage's references, rules for several stages in `shared/` (shop identity, tone, report format). The owner's quality bar (setup Q5) becomes audit checks.
5. Find what differs from one owner to another and stays the same across runs (shop name, tone examples). These become placeholder variables for setup.
6. Find what changes every run (the week, the product, the customer). These are collected in the chat at the start of each run, not in setup.
7. Find optional stages some runs might skip.
8. Note any system tools a stage needs (for example Python). Prefer stages that only read and write text.
9. **[Checkpoint]** Present the draft job map. Ask: are all stages captured? Any to combine or split?
10. Run the audit checks below. If any fail, revise before saving.
11. Write the job map.

## Checkpoints

| After Step | Agent Presents | Human Decides |
|------------|---------------|---------------|
| 9 | Draft job map: stages with inputs and outputs, shared context, setup variables, per-run details, optional stages | Whether the stage breakdown and handoff points are right |

## Audit

| Check | Pass Condition |
|-------|---------------|
| Foundations | The Product, the Factory and the Process are written down |
| Stage clarity | Every stage has one responsibility and one named output artifact |
| Start small | 2 or 3 stages, unless the owner asked for more after hearing why fewer is better |
| Input chain | Every stage's inputs come from the owner or from an earlier stage |
| Shared context | Cross-stage resources are listed apart from stage-only references |
| Variables split | Setup variables and per-run details are listed separately |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Job map | `output/job-map.md` | Product, Factory, Process, quality bar; stages with inputs and outputs, shared context, setup variables, per-run details, optional stages, tools |
