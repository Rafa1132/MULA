// The agent builder opens as guided steps (a walk through the sectors) or as the structure (every sector
// in its tabs, the ICM layers as they are). Both edit the same draft; only the way in differs.

import { SECTORS } from "./sectors.ts";
import type { Sector } from "./sectors.ts";

export type View = "guided" | "structure";

// Where the person's last choice of view is kept, so it survives a reload.
export const VIEW_KEY = "mula.agent-builder.view";

/** What each sector asks for in the guided steps, in the words a first-time builder needs. */
export const GUIDE: Record<Sector, { title: string; hint: string }> = {
  agent: {
    title: "Describe",
    hint: "Name the agent and say what it does and when to use it. Mula writes the first files from this.",
  },
  stages: {
    title: "Stages",
    hint: "Plan the stages in the order they run. Each card is one stage: what it reads, does and writes.",
  },
  shared: {
    title: "Shared files",
    hint: "Add facts every stage can read, such as your voice, prices or rules. Skip this if there are none.",
  },
  deployment: {
    title: "Check",
    hint: "Mula checks the files. Fix anything it lists, then save.",
  },
};

/**
 * The sector one guided step before or after `current`. The walk stops at either end instead of wrapping,
 * so Back on the first step and Next on the last keep the same step.
 */
export function guideStep(current: Sector, step: 1 | -1): Sector {
  const index = SECTORS.findIndex((sector) => sector.id === current);
  const next = Math.min(SECTORS.length - 1, Math.max(0, index + step));
  return SECTORS[next].id;
}

/**
 * The view to open: the person's saved choice if there is one, else guided for a new agent and the
 * structure for a saved one, which they already know.
 */
export function initialView(stored: string | null, isNew: boolean): View {
  if (stored === "guided" || stored === "structure") return stored;
  if (isNew) return "guided";
  return "structure";
}

// The steps an agent needs before it can be saved. Shared files are optional, so they aren't counted.
export const REQUIRED_STEPS: Sector[] = ["agent", "stages", "deployment"];

export type Progress = { done: number; total: number; next: Sector | null };

/** How many required steps are finished, and the first one still to do (null when all are). */
export function progressOf(finished: Partial<Record<Sector, boolean>>): Progress {
  let done = 0;
  let next: Sector | null = null;
  for (const step of REQUIRED_STEPS) {
    if (finished[step]) {
      done += 1;
    } else if (next === null) {
      next = step;
    }
  }
  return { done, total: REQUIRED_STEPS.length, next };
}

/** The line under the progress bar: how many steps are left and which is next, or that it's ready to save. */
export function progressSummary(progress: Progress): string {
  if (progress.next === null) {
    return `All ${progress.total} required steps are done. Save when you're ready.`;
  }
  const left = progress.total - progress.done;
  let word = "steps";
  if (left === 1) word = "step";
  return `${progress.done} of ${progress.total} required steps done: ${left} ${word} to go, next ${GUIDE[progress.next].title}.`;
}
