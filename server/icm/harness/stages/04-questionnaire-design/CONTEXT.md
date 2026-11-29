# Stage 04: Questionnaire Design

Write the setup questionnaire that fills the workspace's placeholders.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Discovery | `01-discovery/output/job-map.md` | Setup variables and per-run details | Which values are asked once and which every run |
| 4 | Scaffolding | `03-scaffolding/output/scaffold-log.md` | Full file | Which files were written |
| user | Workspace | `(the workspace folder named in this chat)` | Files containing `{{` placeholders | Where every placeholder lives |
| 3 | Template | `references/templates/questionnaire-template.md` | Full file | Format and design rules |
| 3 | Syntax | `references/placeholder-syntax.md` | "Conditional Sections" and "Questionnaire Mapping" | Conditional and mapping rules |

## Process

1. List every `{{PLACEHOLDER}}` in the workspace folder.
2. Split them: setup values (the same every run) become questions; per-run details are asked by the first stage at the start of each run, not here.
3. For each setup placeholder, write one question: plain wording, the placeholder it fills, the files it appears in, the answer type, and a default or example.
4. For tone or style, ask for two or three example sentences rather than a description.
5. List values that can be worked out from another answer under that question, instead of asking again.
6. Write all questions as one flat numbered list, answerable in one message.
7. Add yes/no questions for optional stages: if no, remove that stage folder or `{{?SECTION}}` block.
8. Check that every setup placeholder has a question, and every question names a placeholder it fills (or removes a stage).
9. Run the audit checks below. If any fail, revise.
10. Write the questionnaire to the workspace's `setup/questionnaire.md`, and the same text to this stage's output.

## Audit

| Check | Pass Condition |
|-------|---------------|
| Coverage | Every setup placeholder has a question |
| Per-run separation | No per-run detail is asked in setup |
| Flat | One numbered list, no groupings |
| Defaults | Every question has a default or example |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Questionnaire | `output/questionnaire.md` | The copy written to the workspace's `setup/questionnaire.md` |
