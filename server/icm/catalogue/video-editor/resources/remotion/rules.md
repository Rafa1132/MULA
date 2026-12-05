# Remotion Rules

How the build stage uses the templates in this folder.

## Versions

- `remotion` and `@remotion/cli` must be the same exact version, with no `^` or `~`. The templates pin `4.0.548`.
- Never add another `@remotion/*` package unless the spec needs it.

## Files

- Write each template as a real file, at the path its heading names, under `remotion/` in the stage's `output/`.
- The owner's footage goes in `remotion/public/`. A clip's `file` in the spec is a name inside `public/`, with no folders and no absolute path.
- Do not reference the network: no remote URLs for video, images or fonts.

## Time

- The spec holds seconds. Only `src/spec.ts` turns seconds into frames (`toFrames`). Do not convert anywhere else.
- `Root.tsx` takes the composition's length from `totalFrames`, so it always matches the clips.
- A spec with no clips cannot render: stop and say so.

## Code

- No ternary operators; use `if`/`else`.
- Do not add libraries, effects or animation that the spec does not ask for.
