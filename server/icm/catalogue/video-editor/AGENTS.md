# Video editor

Turns raw clips into an edit plan, a spec and a Remotion project. Last updated: 2026-12-06

## Folder Map

```
video-editor/
├── AGENTS.md, CLAUDE.md     (you are here: Layer 0)
├── CONTEXT.md               (Layer 1: task routing)
├── SKILL.md                 (makes the folder a skill)
├── setup/questionnaire.md   (platform, length, frame rate, size)
├── shared/video.md          (facts every stage uses)
├── resources/               (platforms, caption styles, transitions, Remotion templates)
└── stages/                  (01-intake, 02-plan, 03-spec, 04-build)
```

## Runs

Each chat is one run. Write every stage's outputs in the run folder the chat names, under `[stage]/output/`, never in this folder. Rendering happens on the owner's computer, not here.

## Triggers

| Keyword | Action |
|---------|--------|
| `setup` | Ask the questions in `setup/questionnaire.md` and fill in the placeholders |
| `status` | Show which of the four stages in this run are COMPLETE or PENDING |

## Routing

| Task | Go To |
|------|-------|
| List the clips and the goal | `stages/01-intake/CONTEXT.md` |
| Order and trim the clips | `stages/02-plan/CONTEXT.md` |
| Write the spec, captions and title | `stages/03-spec/CONTEXT.md` |
| Build the Remotion project | `stages/04-build/CONTEXT.md` |

## What to Load

| Task | Load These | Do NOT Load |
|------|-----------|-------------|
| Intake | `shared/video.md`, `resources/platforms.md` | later stages |
| Plan | `01-intake/output/`, `shared/video.md`, `resources/transitions.md` | `resources/remotion/` |
| Spec | `02-plan/output/`, `shared/video.md`, `resources/` except `remotion/` | `resources/remotion/` |
| Build | `03-spec/output/`, `resources/remotion/` | stages 01 and 02 |

## Naming

Documents start with the run slug, such as `[run-slug]-plan.md`. The Remotion project and `RENDER.md` keep fixed names, because the tools expect them.
