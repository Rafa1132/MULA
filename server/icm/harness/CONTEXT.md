# Workspace Harness

Builds or edits one workspace, five stages from discovery to validation.

## Task Routing

| Task Type | Go To | Description |
|-----------|-------|-------------|
| Understand the job | `stages/01-discovery/CONTEXT.md` | Asks about the job and writes the job map |
| Formalize stage contracts | `stages/02-mapping/CONTEXT.md` | Turns the job map into stage contracts |
| Write the workspace's files | `stages/03-scaffolding/CONTEXT.md` | Writes AGENTS.md, CONTEXT.md, stages and references |
| Design the setup questionnaire | `stages/04-questionnaire-design/CONTEXT.md` | Writes `setup/questionnaire.md` |
| Check and fix the workspace | `stages/05-validation/CONTEXT.md` | Checks the workspace and fixes it in place |

## Shared Resources

| Resource | Location | Contains |
|----------|----------|----------|
| Workspace format | `references/workspace-format.md` | The canonical Mula workspace layout and the checks Mula runs |
| ICM conventions | `references/icm-conventions.md`, `references/icm-conventions-2.md` | The ICM patterns and quality guardrails |
| Templates | `references/templates/` | SKILL.md, AGENTS.md, CONTEXT.md, stage and questionnaire templates |
