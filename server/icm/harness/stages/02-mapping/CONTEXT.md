# Stage 02: Mapping

Turn the job map into formal stage contracts and check that work flows one way.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `01-discovery/output/job-map.md` | Full file | The job to formalize |
| 3 | Workspace format | `references/workspace-format.md` | "Stage Contracts: the Layer Column" | The Layer column and output rules |
| 3 | Conventions | `references/icm-conventions.md` | "Pattern 1: Stage Contracts" and "Pattern 3: One-Way Cross-References" | The rules for contracts |

## Process

1. Read the job map.
2. Use the workspace's name from its `SKILL.md`; the owner chose it in Mula and it cannot change here.
3. For each stage, write the Inputs, Process and Outputs contract. Give every input its Layer: `3` for reference files in the workspace, `4` for an earlier stage's output in the run, `user` for something asked in the chat.
4. Map which stages read which. A stage only reads earlier stages.
5. Give every fact one home (a stage reference or `shared/`). Other files point there.
6. Check that every stage's output is read by a later stage or is the final deliverable.
7. Check that each stage makes exactly one output artifact. If a stage's Process does two different transformations (for example "check the idea and write the script"), split it in two.
8. **[Checkpoint]** Present the dependency diagram and the contracts. Ask: does the flow make sense?
9. Run the audit checks below. If any fail, revise before saving.
10. Write the contracts document.

## Checkpoints

| After Step | Agent Presents | Human Decides |
|------------|---------------|---------------|
| 8 | Dependency diagram and draft contracts | Whether the flow and contracts are right |

## Audit

| Check | Pass Condition |
|-------|---------------|
| One-way flow | No stage reads a later stage |
| Output use | Every output is read later or is the final deliverable |
| Complete contracts | Every stage has Inputs, Process and Outputs, and every input has a Layer |
| One home per fact | No fact is defined in two places |
| One artifact | Every stage's Outputs table names exactly one artifact |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Stage contracts | `output/stage-contracts.md` | Contracts for every stage, ASCII dependency diagram |
