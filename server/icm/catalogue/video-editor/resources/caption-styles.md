# Caption Styles

The spec's `captionStyle` must be one of these names. The look of each lives in the renderer (`tools/remotion/src/Caption.tsx`); this file says which to choose.

| Name | Looks like | Choose it when |
|------|-----------|----------------|
| `bold-bottom` | Large white text with a dark outline near the bottom | Vertical videos for TikTok, Reels and Shorts (the default) |
| `clean-top` | Medium white text near the top, no outline | The subject is at the bottom of the frame |
| `boxed-center` | White text on a dark box in the middle | The footage is busy and plain text is hard to read |

## Rules

- One style for the whole video.
- A caption is at most eight words and fits on two lines.
- Never put text inside the platform's unsafe zone (see `resources/platforms.md`).
