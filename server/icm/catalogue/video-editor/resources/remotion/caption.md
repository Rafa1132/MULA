# Template: Caption.tsx

The three styles named in `resources/caption-styles.md`. Positions respect the safe zones in `resources/platforms.md`.

## remotion/src/Caption.tsx

```tsx
import type { CSSProperties, FC } from "react";
import { AbsoluteFill } from "remotion";
import type { Spec } from "./spec";

const WRAPPER: Record<Spec["captionStyle"], CSSProperties> = {
  "bold-bottom": { justifyContent: "flex-end", paddingBottom: "28%" },
  "clean-top": { justifyContent: "flex-start", paddingTop: "12%" },
  "boxed-center": { justifyContent: "center" },
};

const TEXT: Record<Spec["captionStyle"], CSSProperties> = {
  "bold-bottom": { fontSize: 72, fontWeight: 800, color: "white", textShadow: "0 0 12px black, 0 0 4px black" },
  "clean-top": { fontSize: 56, fontWeight: 600, color: "white" },
  "boxed-center": { fontSize: 60, fontWeight: 700, color: "white", background: "rgba(0, 0, 0, 0.65)", padding: "16px 28px", borderRadius: 12 },
};

export const Caption: FC<{ text: string; styleName: Spec["captionStyle"] }> = ({ text, styleName }) => {
  if (text.trim() === "") {
    return null;
  }
  return (
    <AbsoluteFill style={{ alignItems: "center", textAlign: "center", padding: "0 6%", ...WRAPPER[styleName] }}>
      <div style={{ fontFamily: "sans-serif", ...TEXT[styleName] }}>{text}</div>
    </AbsoluteFill>
  );
};
```
