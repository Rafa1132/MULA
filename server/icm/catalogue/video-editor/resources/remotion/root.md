# Template: Root.tsx

## remotion/src/Root.tsx

```tsx
import type { FC } from "react";
import { Composition } from "remotion";
import { Edit } from "./Edit";
import { edit, totalFrames } from "./spec";

export const Root: FC = () => {
  return (
    <Composition
      id="Edit"
      component={Edit}
      durationInFrames={totalFrames(edit)}
      fps={edit.fps}
      width={edit.width}
      height={edit.height}
    />
  );
};
```
