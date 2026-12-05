# Template: config and entry point

## remotion/remotion.config.ts

```ts
import { Config } from "@remotion/cli/config";

Config.setVideoImageFormat("jpeg");
Config.setOverwriteOutput(true);
```

## remotion/src/index.ts

```ts
import { registerRoot } from "remotion";
import { Root } from "./Root";

registerRoot(Root);
```
