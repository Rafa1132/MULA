# Stage 03: Spec

Turn the plan into the spec the renderer reads, and write the words for the video.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `02-plan/output/[run-slug]-plan.md` | Full file | The order, trims and transitions |
| 3 | Reference | `shared/video.md` | Full file | Frame rate, size, platform |
| 3 | Reference | `resources/caption-styles.md` | Full file | The caption style names |
| 3 | Reference | `resources/platforms.md` | Section for the platform | Safe zones |

## Process

1. Write spec.json with `fps`, `width`, `height`, `title`, `captionStyle` and a `clips` list. Each clip has `file` (its name in the footage folder, no folders), `fromSeconds`, `toSeconds`, `caption` and `transition`.
2. Use only the file names, trims and transitions from the plan. `toSeconds` must be greater than `fromSeconds`.
3. Choose one caption style by the rules in the references.
4. Write one caption per clip, at most eight words; leave it empty where no text is needed.
5. Write a one-line description for the platform and three hashtags. Save both files to output/.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Spec | `output/[run-slug]-spec.json` | JSON, the shape described in Process step 1 |
| Copy | `output/[run-slug]-copy.md` | Markdown: title, description, hashtags, the captions with their times |
