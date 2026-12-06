# Stage 03: Reply

Draft a reply for each DRAFT message and summarise what customers ask.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `02-triage/output/[run-slug]-triage.md` | Full file | The decisions and topic counts |
| 3 | Reference | `shared/shop.md` | Full file | Shop name, tone and policies |

## Process

1. Write a reply for each DRAFT message in the shop's tone, starting with the customer's name when known.
2. Use only facts from the shop's policies; where a detail is missing, write it in [square brackets] for the owner to fill in.
3. For each OWNER message, write one line saying what the owner needs to decide.
4. End with the three most common questions and a suggested answer to put in the shop's FAQ.
5. The owner sends every reply; do not claim anything was sent. Save it to output/.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Replies | `output/[run-slug]-replies.md` | Replies by message number, owner decisions, then the FAQ suggestions |
