# Stage 02: Triage

Decide which messages can get a drafted reply and which the owner must answer.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `01-collect/output/[run-slug]-messages.md` | Full file | The sorted messages |
| 3 | Reference | `stages/02-triage/references/rules.md` | Full file | What may be drafted |

## Process

1. Apply the rules in the references to every message.
2. Mark each message DRAFT or OWNER, with a one-line reason.
3. Count how many messages each topic has and list the topics, most common first.
4. Never guess a fact the shop's policies do not state; mark those OWNER.
5. Save the result to output/.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Triage | `output/[run-slug]-triage.md` | Table of decisions, then a topic count table |
