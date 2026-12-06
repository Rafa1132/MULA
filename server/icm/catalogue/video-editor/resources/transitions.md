# Transitions

The spec's `transition` for a clip is one of these names.

| Name | What happens | Frames |
|------|--------------|--------|
| `cut` | The clip starts at once | 0 |
| `fade` | The clip fades in over the first frames | 8 (set in `Edit.tsx`) |

## Rules

- The first clip is always `cut`.
- Default to `cut`. Use `fade` only where the story changes place or time, and at most twice in a video.
- A transition does not change a clip's length: the clips' durations still add up to the target.
