# Stage 02: Plan

Order the kept clips into a short story that fits the target length.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `01-intake/output/[run-slug]-brief.md` | Full file | The goal and the kept clips |
| 3 | Reference | `shared/video.md` | Full file | Target length |
| 3 | Reference | `resources/transitions.md` | Full file | Which transitions exist |

## Process

1. Open with the strongest moment in the first three seconds; viewers leave early.
2. Order the kept clips so the video has a start, a middle and an end.
3. Give each clip an in point and an out point in seconds, inside the source file's length, and a duration.
4. The durations must add up to the target length or less; trim the weakest clips first.
5. Choose a transition for each clip, following the rules in the references. Save the plan to output/.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Edit plan | `output/[run-slug]-plan.md` | Table: order, file, in, out, duration, transition, note; total length underneath |
