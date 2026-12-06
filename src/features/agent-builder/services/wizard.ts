// The new-agent window: three steps, one per part of an agent. Only the agent name and folder name are
// required; the rest can be skipped and filled in later on the agent's page, which saves it as a Draft.

import { identityProblems, nameProblems, sharedProblems, wiringProblems } from "./draft.ts";
import type { AgentDraft } from "./draft.ts";

export type WizardStep = "agent" | "stages" | "shared";

export const WIZARD_STEPS: { id: WizardStep; label: string }[] = [
  { id: "agent", label: "Agent" },
  { id: "stages", label: "Stages" },
  { id: "shared", label: "Shared files" },
];

/** What stops Next (or Create agent) on this step: the step must be complete. */
export function nextProblems(step: WizardStep, draft: AgentDraft): string[] {
  if (step === "agent") return identityProblems(draft);
  if (step === "stages") {
    if (draft.stages.length === 0) return ["Add at least one stage, or skip this step for now."];
    return wiringProblems(draft).map((problem) => problem.message);
  }
  return sharedProblems(draft);
}

/** What stops Skip for now: the agent name and folder name can't be skipped. */
export function skipProblems(step: WizardStep, draft: AgentDraft): string[] {
  if (step === "agent") return nameProblems(draft);
  return [];
}

/** Whether skipping this step leaves out something the owner has already written here. */
export function skipDropsWork(step: WizardStep, draft: AgentDraft): boolean {
  if (step === "agent") return draft.description.trim() !== "";
  if (step === "stages") return draft.stages.some((stage) => stage.title.trim() !== "" || stage.process.some((item) => item.trim() !== ""));
  return draft.shared.length > 0;
}

/**
 * The draft with this step's part left for later: no description, no stages, or no shared files. Without
 * shared files, any stage input that read one goes too, so the stages still describe files that exist.
 */
export function skipStep(step: WizardStep, draft: AgentDraft): AgentDraft {
  if (step === "agent") return { ...draft, description: "" };
  if (step === "stages") return { ...draft, stages: [] };
  const removed = new Set(draft.shared.map((file) => file.id));
  const stages = draft.stages.map((stage) => ({
    ...stage,
    inputs: stage.inputs.filter((input) => !(input.layer === "3" && removed.has(input.file))),
  }));
  return { ...draft, shared: [], stages };
}

/** The step after `step`, or null after the last one. */
export function stepAfter(step: WizardStep): WizardStep | null {
  const index = WIZARD_STEPS.findIndex((item) => item.id === step);
  if (index + 1 >= WIZARD_STEPS.length) return null;
  return WIZARD_STEPS[index + 1].id;
}

/** The step before `step`, or null for the first one. */
export function stepBefore(step: WizardStep): WizardStep | null {
  const index = WIZARD_STEPS.findIndex((item) => item.id === step);
  if (index <= 0) return null;
  return WIZARD_STEPS[index - 1].id;
}
