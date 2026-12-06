# Stage 01: Intake

List the owner's raw clips by exact file name and pin down what the video is for.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| user | Owner | `(conversation)` | The clips (file name, length, what happens) and what the video should achieve | The raw material |
| 3 | Reference | `shared/video.md` | Full file | Platform, target length, frame rate, size |
| 3 | Reference | `resources/platforms.md` | Section for the platform | Limits to warn about |

## Process

1. Ask for the clips if the owner has not given them: the folder they are in, each exact file name (with extension), the length in seconds and one line on what happens.
2. Ask what the video is for (sell a product, show behind the scenes, announce something) and who watches it.
3. Mark clips that are unusable (shaky, too dark, no clear subject) and say why.
4. Warn if the size or target length does not suit the platform.
5. Do not invent clips or lengths; ask once if something is missing. Save the brief to output/.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Brief | `output/[run-slug]-brief.md` | Goal and audience in two lines, a 'Footage folder:' line with its full path, then a table of clips: file, length, what happens, keep or drop |
