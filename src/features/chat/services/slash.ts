// The `/` menu in the composer: which commands match what has been typed. Pure, so it can be tested.

export type SlashCommand = {
  name: string;
  description: string;
  argument_hint: string;
  builtin: boolean;
  // false for commands that only work in a terminal; they are listed but can't be picked.
  available: boolean;
};

export const MAX_MENU = 8;

/** The text after "/" while a command name is being typed (no space yet), else null. */
export function slashQuery(draft: string): string | null {
  if (!draft.startsWith("/")) return null;
  const rest = draft.slice(1);
  if (/\s/.test(rest)) return null;
  return rest;
}

/** Commands whose name starts with the query first, then ones that contain it, then ones whose description does. */
export function matchCommands(commands: SlashCommand[], query: string): SlashCommand[] {
  const needle = query.toLowerCase();
  const starts: SlashCommand[] = [];
  const contains: SlashCommand[] = [];
  const described: SlashCommand[] = [];
  for (const command of commands) {
    const name = command.name.toLowerCase();
    if (name.startsWith(needle)) starts.push(command);
    else if (name.includes(needle)) contains.push(command);
    else if (needle.length >= 3 && command.description.toLowerCase().includes(needle)) described.push(command);
  }
  return [...starts, ...contains, ...described].slice(0, MAX_MENU);
}

/** What the field holds after picking a command: "/name " ready for its argument. */
export function completion(command: SlashCommand): string {
  return `/${command.name} `;
}

/** Where the highlight goes for an arrow key, wrapping around. */
export function moveActive(current: number, count: number, key: "ArrowDown" | "ArrowUp"): number {
  if (count <= 0) return 0;
  if (key === "ArrowDown") return (current + 1) % count;
  return (current - 1 + count) % count;
}
