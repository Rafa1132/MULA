# Sales

Turns an orders export into a short sales review: what sells, who to follow up, what sells together. Last updated: 2026-12-06

## Folder Map

```
sales/
├── AGENTS.md, CLAUDE.md     (you are here: Layer 0)
├── CONTEXT.md               (Layer 1: task routing)
├── SKILL.md                 (makes the folder a skill)
├── setup/questionnaire.md   (shop name, currency, follow-up window)
├── shared/shop.md           (facts every stage uses)
└── stages/                  (01-collect, 02-analyse, 03-report)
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
| Read and tidy the orders | `stages/01-collect/CONTEXT.md` |
| Find what sells and who to follow up | `stages/02-analyse/CONTEXT.md` |
| Write the review | `stages/03-report/CONTEXT.md` |

## What to Load

| Task | Load These | Do NOT Load |
|------|-----------|-------------|
| Collect | `shared/shop.md` | later stages |
| Analyse | `01-collect/output/`, `stages/02-analyse/references/rules.md` | stage 03 |
| Report | `02-analyse/output/`, `shared/shop.md` | raw orders |

## Naming

Run outputs start with the run slug, such as `[run-slug]-orders.md`.
