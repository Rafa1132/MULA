# Template: spec.ts

The only file that reads `spec.json` and the only place seconds become frames.

## remotion/src/spec.ts

```ts
import spec from "./spec.json";

export type Clip = {
  file: string;
  fromSeconds: number;
  toSeconds: number;
  caption: string;
  transition: "cut" | "fade";
};

export type Spec = {
  fps: number;
  width: number;
  height: number;
  title: string;
  captionStyle: "bold-bottom" | "clean-top" | "boxed-center";
  clips: Clip[];
};

export const edit = spec as Spec;

/** The one place seconds become frames. */
export function toFrames(seconds: number, fps: number): number {
  return Math.round(seconds * fps);
}

export function clipFrames(clip: Clip, fps: number): number {
  return toFrames(clip.toSeconds, fps) - toFrames(clip.fromSeconds, fps);
}

export function totalFrames(value: Spec): number {
  let total = 0;
  for (const clip of value.clips) {
    total += clipFrames(clip, value.fps);
  }
  return total;
}
```
