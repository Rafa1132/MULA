# Stage 05: Validation

Check the workspace against the format and conventions, and fix it in place.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| user | Workspace | `(the workspace folder named in this chat)` | Entire folder | The workspace to check |
| 4 | Questionnaire | `04-questionnaire-design/output/questionnaire.md` | Full file | What setup should ask |
| 3 | Workspace format | `references/workspace-format.md` | "Limits Mula Checks" and "Stage Contracts: the Layer Column" | The rules Mula enforces |
| 3 | Conventions | `references/icm-conventions.md` | "Pattern 6: CONTEXT.md = Routing, Not Content" | The judgment checks |
| 3 | Conventions | `references/icm-conventions-2.md` | Patterns 11, 12 and "Quality Guardrails" | The judgment checks |

## Process

1. Check the workspace has `SKILL.md`, `AGENTS.md` (Layer 0) with `CLAUDE.md` holding only `@AGENTS.md`, the top-level `CONTEXT.md` (Layer 1), every stage's `CONTEXT.md` and `setup/questionnaire.md` (when it has placeholders).
2. Check every input path: Layer 3 files exist in the workspace; Layer 4 inputs come from an earlier stage's `output/`.
3. Check every output is inside its stage's `output/`.
4. Check every placeholder has a question, and every question's placeholder appears in a file.
5. Check every `{{?SECTION}}` block wraps a whole section.
6. Check each CONTEXT.md holds routing only: no long rules or examples (those belong in references).
7. Check creative stages have a checkpoint and writing or building stages have an audit.
8. Check `AGENTS.md` is under 50 lines, routes without describing (no rules or tone in it), and has a Naming section; each stage makes one output artifact; every AGENTS.md and CONTEXT.md has a `Last updated:` line; a first workspace has 2 or 3 stages.
9. Check sizes, names and that there are no em dashes.
10. Fix every problem in the workspace folder, showing the owner each change, then re-run the failed checks.
11. Write the validation report. Tell the owner: Mula checks the workspace again on its page; with no problems it turns Ready, and a new chat with it starts a run.

## Audit

| Check | Pass Condition |
|-------|---------------|
| Complete | The workspace folder has SKILL.md, CLAUDE.md, AGENTS.md, CONTEXT.md and every stage CONTEXT.md |
| Report | Every check above has a pass or fail line, with fixes listed |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Validation report | `output/validation-report.md` | Pass or fail per check, issues found, fixes applied |
