# Agent builder

`/agents/new`: create an agent by writing each layer of the ICM architecture, without a project. The agent
is saved to the signed-in account's own agents (the inventory) and can then be added to any project.

## Steps

One step per layer, and any step can be opened from the row at the top:

- **Name and description**: the title, the folder name (made from the title unless edited) and the
  description. Becomes `SKILL.md`.
- **Layer 0, Identity**: the purpose. Becomes `AGENTS.md` (with the folder map and routing Mula adds) and
  `CLAUDE.md`.
- **Layer 1, Routing**: an optional overview. The routing table is made from the stages and shown here.
- **Layer 2, Stages**: the stages as cards, left to right in run order (`StageBoard`). Drag a card, or use
  its ← → buttons, to change the order; folder numbers follow. Choosing a card opens its editor below
  (`StageEditor`): inputs (from you, a reference file, or an earlier stage's output), process steps,
  outputs, and the stage's own reference files.
- **Layer 3, Reference**: shared files for every stage (`FileList`); each stage's own references are
  listed with a link to their card.
- **Layer 4, Working artifacts**: nothing to write. It shows which stage reads which earlier output.
- **Review and save** (`ReviewStep`): what is left to fix, the server's validator findings
  (`POST /api/inventory/agents/check`), the files Mula will write, and **Save agent**
  (`POST /api/inventory/agents`). Saving goes to `/workspace?added=<name>#agents`.

## Dashboard

`/agents/<name>` (`AgentDashboard`), opened from an agent's card under Your agents. The header shows the
version, Ready or Needs fixing, and the validator's findings. On the left, the agent's folder as a tree
(`FileTree`, top-level entries labelled with their layer); a file opens in `FileView`, where a text file can
be edited and saved (`PUT /api/inventory/agents/<name>/file`). On the right, the stages as the builder's
cards and editor; changes collect in a bar at the bottom until **Save changes**
(`PUT /api/inventory/agents/<name>`) or **Discard**. Every save is validated by Mula and becomes the next
version.

Stages are edited as cards in one of two ways (`Mode` in `AgentDashboard`):

- **Whole agent**, for agents in the builder's shape (`spec` in the detail, read back exactly by
  `editable_spec` in `server/src/features/icm/compose.py`, and `fromSpec` on the page): cards can also be
  reordered, added and deleted, and the whole agent is saved at once (`PUT /api/inventory/agents/<name>`).
- **Stage by stage**, for any other agent whose stage contracts read back exactly (`stages` in the detail,
  `read_stages`), such as the Catalogue's Sales with its questionnaire: the order is fixed, each changed stage
  is saved on its own (`PUT /api/inventory/agents/<name>/stages/<folder>`), and every other file stays as it
  is. Outputs keep their saved file names and format text (`fromStages`).

Otherwise (a stage written in a way the cards can't reproduce) stages are edited as files. File editing is
off while stage changes are unsaved. The builder reserves the folder name `new`, since `/agents/new` is the
builder.

## Draft

`services/draft.ts` holds the draft and is pure, so it is tested with `node --test`. Stages, outputs and files
have stable ids: a Layer 4 input names its stage and output by id, so moving a card never rewires it. An
input left reading a stage that now comes later is reported on its card (`wiringProblems`) until it is
fixed. `toSpec` turns ids into the positions and file names the server takes
(`server/src/features/icm/compose.py`, which writes the files).

The draft is kept in `localStorage` (`mula.agent-builder.draft`) while signed in, restored only if it has
the shape this page writes, and cleared on save or **Start over**.

## Tests

`tests/draft.test.mjs` (`npm test`). The server side: `server/src/features/icm/tests/test_compose.py` and the
agent builder tests in `test_routes.py`.
