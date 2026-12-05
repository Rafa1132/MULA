# Stage 04: Build

Write a Remotion project that plays the spec, and the commands to render it on the owner's computer.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `03-spec/output/[run-slug]-spec.json` | Full file | The clips, trims and captions |
| 3 | Reference | `resources/remotion/rules.md` | Full file | Versions and rules |
| 3 | Reference | `resources/remotion/package.md` | Full file | package.json and tsconfig.json |
| 3 | Reference | `resources/remotion/config.md` | Full file | remotion.config.ts and index.ts |
| 3 | Reference | `resources/remotion/spec.md` | Full file | spec.ts |
| 3 | Reference | `resources/remotion/root.md` | Full file | Root.tsx |
| 3 | Reference | `resources/remotion/edit.md` | Full file | Edit.tsx |
| 3 | Reference | `resources/remotion/caption.md` | Full file | Caption.tsx |

## Process

1. Check the spec: at least one clip, and every `toSeconds` greater than its `fromSeconds`. If not, stop and say what is wrong.
2. Write each template as a real file under `output/remotion/`, exactly as the reference gives it.
3. Copy the spec to `output/remotion/src/spec.json`, unchanged.
4. Make the folder `output/remotion/public/`. If the footage is visible, copy each clip into it; otherwise list the files to place there.
5. Write `output/RENDER.md`: put the footage in `public/`, run `npm install`, then `npm run studio` to preview and `npm run render` to make `out/video.mp4`.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Remotion project | `output/remotion/` | package.json, tsconfig.json, remotion.config.ts, src/ (index.ts, Root.tsx, Edit.tsx, Caption.tsx, spec.ts, spec.json), public/ |
| Render guide | `output/RENDER.md` | Markdown: the clips to place, the commands, and the expected length in seconds |
