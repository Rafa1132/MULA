# Template: Edit.tsx

Plays the clips one after another. Each clip is trimmed with `trimBefore` and `trimAfter` (frames of the source file) and shows its caption.

## remotion/src/Edit.tsx

```tsx
import type { FC, ReactNode } from "react";
import { AbsoluteFill, interpolate, OffthreadVideo, Sequence, staticFile, useCurrentFrame } from "remotion";
import { Caption } from "./Caption";
import { clipFrames, edit, toFrames } from "./spec";
import type { Clip } from "./spec";

const FADE_FRAMES = 8;

const ClipView: FC<{ clip: Clip }> = ({ clip }) => {
  // Inside a Sequence the frame counts from the start of this clip.
  const frame = useCurrentFrame();
  let opacity = 1;
  if (clip.transition === "fade") {
    opacity = interpolate(frame, [0, FADE_FRAMES], [0, 1], { extrapolateRight: "clamp" });
  }
  return (
    <AbsoluteFill style={{ opacity }}>
      <OffthreadVideo
        src={staticFile(clip.file)}
        trimBefore={toFrames(clip.fromSeconds, edit.fps)}
        trimAfter={toFrames(clip.toSeconds, edit.fps)}
        style={{ width: "100%", height: "100%", objectFit: "cover" }}
      />
      <Caption text={clip.caption} styleName={edit.captionStyle} />
    </AbsoluteFill>
  );
};

export const Edit: FC = () => {
  const sequences: ReactNode[] = [];
  let from = 0;
  for (const clip of edit.clips) {
    const durationInFrames = clipFrames(clip, edit.fps);
    sequences.push(
      <Sequence key={from} from={from} durationInFrames={durationInFrames}>
        <ClipView clip={clip} />
      </Sequence>,
    );
    from += durationInFrames;
  }
  return <AbsoluteFill style={{ backgroundColor: "black" }}>{sequences}</AbsoluteFill>;
};
```
