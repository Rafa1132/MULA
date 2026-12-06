// The edit a run renders: the spec.json that stage 03 writes, passed in with --props.
// This is the only file that knows its shape and the only place seconds become frames.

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

/** Shown by `remotion studio` when no spec is passed: an empty vertical edit. */
export const EMPTY_SPEC: Spec = {
  fps: 30, width: 1080, height: 1920, title: "", captionStyle: "bold-bottom", clips: [],
};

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
