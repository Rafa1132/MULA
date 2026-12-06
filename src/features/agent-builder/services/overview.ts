// What the top of a saved agent's page shows: the line under its name and its stages in one row. Pure, so
// it is tested with node --test.

export type AgentState = "Ready" | "Draft" | "Needs fixing";

export type StageChip = { number: string; title: string };

/** Whether the agent can be added to a project: a Draft has parts left for later; errors need fixing first. */
export function agentState(status: "draft" | "ready" | undefined, hasErrors: boolean): AgentState {
  if (status === "draft") return "Draft";
  if (hasErrors) return "Needs fixing";
  return "Ready";
}

/** "Ready · Saved 12/6/2026". The date comes formatted, so the caller picks the locale. */
export function savedLine(state: AgentState, savedOn: string): string {
  if (!savedOn) return state;
  return `${state} · Saved ${savedOn}`;
}

/** The stages in run order, numbered from 01 as their folders are. An unnamed stage still gets a label. */
export function stageChips(titles: string[]): StageChip[] {
  return titles.map((title, index) => {
    let label = title.trim();
    if (!label) label = "Untitled stage";
    // A stage the cards can't show exactly is named by its folder (`04-render`); show it as a title.
    if (/^\d+[-_]/.test(label)) label = titleFromFolder(label);
    return { number: String(index + 1).padStart(2, "0"), title: label };
  });
}

/** A stage's title from its folder, for agents whose stages aren't cards: `03-spec` → `Spec`. */
export function titleFromFolder(folder: string): string {
  const words = folder.replace(/^\d+[-_]/, "").replace(/[-_]+/g, " ").trim();
  if (!words) return folder;
  return words.charAt(0).toUpperCase() + words.slice(1);
}
