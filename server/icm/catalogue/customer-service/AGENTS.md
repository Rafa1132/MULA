# Customer service

Turns customer messages into drafted replies and a list of common questions. Last updated: 2026-12-06

## Folder Map

```
customer-service/
├── AGENTS.md, CLAUDE.md     (you are here: Layer 0)
├── CONTEXT.md               (Layer 1: task routing)
├── SKILL.md                 (makes the folder a skill)
├── setup/questionnaire.md   (shop name, tone, return policy)
├── shared/shop.md           (facts every stage uses)
└── stages/                  (01-collect, 02-triage, 03-reply)
```

## Runs

Each chat is one run. Write every stage's outputs in the run folder the chat names, under `[stage]/output/`, never in this folder.

## Triggers

| Keyword | Action |
|---------|--------|
| `setup` | Ask the questions in `setup/questionnaire.md` and fill in the placeholders |
| `status` | Show which of the three stages in this run are COMPLETE or PENDING |

## Routing

| Task | Go To |
|------|-------|
| Sort the customer messages | `stages/01-collect/CONTEXT.md` |
| Decide what can be answered by the agent | `stages/02-triage/CONTEXT.md` |
| Draft the replies | `stages/03-reply/CONTEXT.md` |

## What to Load

| Task | Load These | Do NOT Load |
|------|-----------|-------------|
| Collect | `shared/shop.md` | later stages |
| Triage | `01-collect/output/`, `stages/02-triage/references/rules.md` | stage 03 |
| Reply | `02-triage/output/`, `shared/shop.md` | raw messages |

## Naming

Run outputs start with the run slug, such as `[run-slug]-messages.md`.
