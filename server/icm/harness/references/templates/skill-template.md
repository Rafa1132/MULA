---
name: [workspace-name]
description: [What this workspace produces, and when to use it. One or two sentences.]
---

# [Workspace Name]

[One sentence: what this workspace does.]

This file only makes the workspace a skill that Claude Code can find. The workspace itself follows ICM:

1. Read `AGENTS.md` (Layer 0: where you are, folder map, triggers, what to load). `CLAUDE.md` points to it.
2. Read `CONTEXT.md` (Layer 1: which stage handles the task, and the shared resources).
3. Go to that stage's `stages/[NN-name]/CONTEXT.md` (Layer 2) and load only what its Inputs table names.

<!-- Keep this file short: the routing lives in AGENTS.md and CONTEXT.md. -->
