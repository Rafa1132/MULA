# Stage 04: Render

Render the spec into the finished video with this agent's renderer, on the owner's computer.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `03-spec/output/[run-slug]-spec.json` | Full file | The clips, trims and captions |
| 4 | Previous stage | `01-intake/output/[run-slug]-brief.md` | Footage folder line | Where the clips are |
| 3 | Reference | `setup/tools.md` | Full file | Installing the renderer if it isn't ready |

## Process

1. Check the spec: at least one clip, and every `toSeconds` greater than its `fromSeconds`. If not, stop and say what is wrong.
2. If `.tools/ready.json` is missing or doesn't list `remotion`, follow `setup/tools.md` first.
3. Check that every clip's `file` is in the footage folder. If one is missing, stop and name it.
4. In the renderer's folder (the `remotion` path in `.tools/ready.json`), run `npx remotion render src/index.ts Edit [video] --props=[spec] --public-dir=[footage]`, with full paths: [video] is this stage's `output/[run-slug]-video.mp4`, [spec] the spec above, [footage] the footage folder.
5. In the same folder, check the video's length with `npx remotion ffprobe -v error -show_entries format=duration [video]`: it should be the sum of the clips' lengths.
6. Write `output/RENDER.md`. The renderer must be on this computer; if you only reach this agent through Mula, write RENDER.md alone and say to download the agent to render.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Video | `output/[run-slug]-video.mp4` | MP4 at the spec's size and frame rate |
| Render notes | `output/RENDER.md` | Markdown: the exact render command, the length, and how to preview with `npx remotion studio` |
