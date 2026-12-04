"use client";

import type { Assignee, AssigneeOption } from "../types";
import { assigneeKey, assigneeLabel } from "../services/columns";

type Props = {
  options: AssigneeOption[];
  // An option's key ("member:<id>" or "agent:<id>"), or "" for nobody.
  value: string;
  onChange: (value: string) => void;
  // The card's current assignee, kept as a choice even when it is no longer an option (a teammate
  // who left), so opening Edit never silently reassigns the card.
  current?: Assignee | null;
};

/** "Who should work on this?": the project's people, then its agents, then nobody. */
export default function AssigneeSelect({ options, value, onChange, current = null }: Props) {
  const people = options.filter((option) => option.kind === "member");
  const agents = options.filter((option) => option.kind === "agent");
  let missing: Assignee | null = null;
  if (current !== null && !options.some((option) => assigneeKey(option) === assigneeKey(current))) missing = current;

  return <label className="board-field">Who should work on it
    <select value={value} onChange={(event) => onChange(event.target.value)}>
      <option value="">Nobody yet</option>
      {missing !== null && <option value={assigneeKey(missing)}>{assigneeLabel(missing)}</option>}
      {people.length > 0 && <optgroup label="People">
        {people.map((option) => <option key={assigneeKey(option)} value={assigneeKey(option)}>{option.name}</option>)}
      </optgroup>}
      {agents.length > 0 && <optgroup label="Agents">
        {agents.map((option) => <option key={assigneeKey(option)} value={assigneeKey(option)}>{option.name}</option>)}
      </optgroup>}
    </select>
  </label>;
}
