# Video editor: Routing

Last updated: 2026-12-06

## Task Routing

| Task Type | Go To | Description |
|-----------|-------|-------------|
| Intake | `stages/01-intake/CONTEXT.md` | Lists the clips by file name and says what the video is for |
| Plan | `stages/02-plan/CONTEXT.md` | Orders the kept clips and gives each an in point, an out point and a duration |
| Spec | `stages/03-spec/CONTEXT.md` | Turns the plan into spec.json and writes the captions, title and hashtags |
| Build | `stages/04-build/CONTEXT.md` | Writes the Remotion project from the spec, with the commands to render it |

## Shared Resources

| Resource | Location | Used By |
|----------|----------|---------|
| Video facts | `shared/video.md` | Intake, Plan, Spec |
| Platforms | `resources/platforms.md` | Intake, Spec |
| Caption styles | `resources/caption-styles.md` | Spec |
| Transitions | `resources/transitions.md` | Plan, Spec |
| Remotion templates | `resources/remotion/` | Build |
