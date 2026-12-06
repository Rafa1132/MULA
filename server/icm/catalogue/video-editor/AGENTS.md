# Video editor

Turns raw clips into an edit plan, a spec and a rendered video. Last updated: 2026-12-06

## Folder Map

```
video-editor/
├── AGENTS.md, CLAUDE.md     (you are here: Layer 0)
├── CONTEXT.md               (Layer 1: task routing)
├── SKILL.md                 (makes the folder a skill)
├── tools.json, setup/       (what it needs; questionnaire.md, tools.md installs it)
├── shared/video.md          (facts every stage uses)
├── resources/               (platforms, caption styles, transitions)
├── tools/remotion/          (the renderer, installed once)
└── stages/                  (01-intake, 02-plan, 03-spec, 04-render)
```

## Runs

Each chat is one run. Write every stage's outputs in the run folder the chat names, under `[stage]/output/`, never in this folder; with none named, use `../video-editor-runs/[run-slug]/`. Before the first stage, follow `setup/tools.md` if `.tools/ready.json` is missing.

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
| Render the video | `stages/04-render/CONTEXT.md` |

## What to Load

| Task | Load These | Do NOT Load |
|------|-----------|-------------|
| Intake | `shared/video.md`, `resources/platforms.md` | later stages |
| Plan | `01-intake/output/`, `shared/video.md`, `resources/transitions.md` | `tools/` |
| Spec | `02-plan/output/`, `shared/video.md`, `resources/` | `tools/` |
| Render | `03-spec/output/`, `setup/tools.md` | `resources/`, `tools/remotion/src/` |

## Naming

Outputs start with the run slug, such as `[run-slug]-plan.md`; only `RENDER.md` keeps a fixed name.
