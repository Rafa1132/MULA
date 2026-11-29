# [Workspace Name]

[One sentence: what this workspace does.] Last updated: [YYYY-MM-DD]

<!-- Layer 0, saved as AGENTS.md (read by Codex and other agents); CLAUDE.md is the line "@AGENTS.md".
     Under 50 lines. It routes; it does not describe: rules and examples belong in references.
     From the ICM repository's workspace-claude-template.md. -->

## Folder Map

```
[workspace-name]/
├── AGENTS.md, CLAUDE.md   (you are here: Layer 0)
├── CONTEXT.md             (Layer 1: task routing)
├── SKILL.md               (makes the workspace a skill)
├── setup/  shared/        (setup questions; cross-stage references)
└── stages/
    ├── 01-[name]/         ([what it makes])
    └── 02-[name]/         ([what it makes])
```

## Runs

Each chat is one run. Write every stage output into this run's folder, under `[stage]/output/`, never into the workspace. The next stage reads it from there, including any edits the owner made.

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

## What to Load

| Task | Load These | Do NOT Load |
|------|-----------|-------------|
| [Task 1] | [minimal file list] | [what to skip and why] |

## Naming

Outputs are named `[run-slug]-[artifact].md`; drafts end in `-draft`, finished files in `-final`.
