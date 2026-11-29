# [Workspace Name]

[One sentence: what this workspace does.]

<!-- Layer 0, saved as AGENTS.md (read by Codex and other agents). CLAUDE.md holds only the line
     "@AGENTS.md", so Claude reads this same file. From the ICM repository's workspace-claude-template.md. -->

## Folder Map

```
[workspace-name]/
├── AGENTS.md          (you are here)
├── CLAUDE.md          (points to AGENTS.md)
├── CONTEXT.md         (start here for task routing)
├── SKILL.md           (makes the workspace a Claude Code skill)
├── setup/             (one-time setup questionnaire)
├── skills/            (optional: bundled skills for domain knowledge)
├── shared/            (cross-stage reference files)
└── stages/
    ├── 01-[name]/     ([brief description])
    ├── 02-[name]/     ([brief description])
    └── 03-[name]/     ([brief description])
```

## Runs

Each chat is one run. The chat names this run's folder. Write every stage output into that run folder, under `[stage]/output/`. Never write into this workspace's own folder.

## Triggers

| Keyword | Action |
|---------|--------|
| `setup` | Run the setup questionnaire in `setup/questionnaire.md` |
| `status` | Show which stages of this run are COMPLETE or PENDING |

## Routing

| Task | Go To |
|------|-------|
| [Task type 1] | `stages/01-[name]/CONTEXT.md` |
| [Task type 2] | `stages/02-[name]/CONTEXT.md` |
| [Task type 3] | `stages/03-[name]/CONTEXT.md` |

## What to Load

<!-- Map each task to its minimal file set. Loading more files dilutes quality.
     The context window is working memory, not storage. -->

| Task | Load These | Do NOT Load |
|------|-----------|-------------|
| [Task 1] | [minimal file list] | [what to skip and why] |
| [Task 2] | [minimal file list] | [what to skip and why] |

## Stage Handoffs

Each stage writes to its own `output/` folder in the run. The next stage reads from there. If the owner edits an output file, the next stage uses the edited version.

<!-- Target: keep this file under 80 lines. -->
