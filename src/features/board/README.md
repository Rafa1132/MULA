# Board page

`/projects/<id>/board`, after Chat in the sidebar. It shows four columns (To do, In progress,
Review, Done) of the project's cards, from `/api/board` (see `server/src/features/board/README.md`).
Each card says who is supposed to work on it: a teammate or an agent. The page only tracks work;
nothing runs when a card moves.

- `services/columns.ts`: pure logic for grouping, labels, assignee keys and labels, "Assigned to me",
  and where a card can move (unit tested).
- `services/board.ts`: the API calls, through `projectFetch`. Card ids are checked before a URL is built.
- `components/BoardPage.tsx`: the page shell (same as Inventory). It has the "Assigned to me" filter
  and reloads every 15 s while the tab is visible, so teammates' changes show up.
- `components/NewCardDialog.tsx`, `CardPanel.tsx` (Move to…, Edit, Archive, comments, history),
  `CardTile.tsx`, `AssigneeSelect.tsx` (people, then agents, then nobody; keeps a teammate who left
  as a choice, so editing never silently reassigns).

Cards move with buttons rather than drag-and-drop, so they work the same with a keyboard and on a
phone. Buttons are ink; mint is reserved for the orchestrator.
