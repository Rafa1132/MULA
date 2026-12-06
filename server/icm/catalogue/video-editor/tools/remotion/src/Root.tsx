import type { FC } from "react";
import { Composition } from "remotion";
import type { CalculateMetadataFunction } from "remotion";
import { Edit } from "./Edit";
import { EMPTY_SPEC, totalFrames } from "./spec";
import type { Spec } from "./spec";

// The length, frame rate and size come from the spec passed in, so one installed project renders every run.
const metadata: CalculateMetadataFunction<Spec> = ({ props }) => {
  if (props.clips.length === 0) {
    throw new Error("The spec has no clips, so there is nothing to render.");
  }
  return { durationInFrames: totalFrames(props), fps: props.fps, width: props.width, height: props.height };
};

export const Root: FC = () => {
  return (
    <Composition
      id="Edit"
      component={Edit}
      defaultProps={EMPTY_SPEC}
      calculateMetadata={metadata}
      durationInFrames={1}
      fps={EMPTY_SPEC.fps}
      width={EMPTY_SPEC.width}
      height={EMPTY_SPEC.height}
    />
  );
};
