# Agent configuration

One page configures an agent, new or saved (`AgentConfigPage`). Agents belong to the signed-in account's own
agents (the inventory), need no project, and can then be added to any project.

- `/agents/new` (**Create new** in the Add an agent window) opens the new-agent page (`NewAgentWizard`): a
  centered column, one step per screen, for each part of an agent, **Agent**, **Stages** and **Shared
  files**. The step line and progress bar are at the top, and **Back**, **Skip for now** and **Next** stay at
  the bottom while the step scrolls. The Stages step widens the column for its cards. Steps already passed
  can be opened again from the step line. **Next** needs the step complete; **Skip for now** leaves that part
  empty, except the agent name and folder name, which every agent needs. The last step's **Create agent**
  saves it (`POST /api/inventory/agents`) and opens it at `/agents/<name>`. **Close** goes back to the
  workspace and keeps what was typed (`mula.agent-builder.draft`). The step rules are pure, in
  `services/wizard.ts`.
- `/agents/<name>` (an agent's card under Your agents) opens a saved agent. **Save changes** saves it as the
  next version; **Discard** drops the changes. Every save is validated by Mula first. **Download** saves the
  agent's folder as `<name>.zip` (`GET /api/inventory/agents/<name>/download`, a plain link): always the saved
  version, without unsaved changes, in the same format the workspace upload takes back.

An agent with a skipped part (no description, no stages) is saved as a **Draft**: its page says what's missing
(`missingParts`), its card says Draft, and it can't be added to a project until it's Ready. A Draft can be
saved a piece at a time; a Ready agent can't be saved back into a Draft.

## Layout

Laid out like a code editor:

- **Top bar**: **← Your agents** (the way back), **Files** (shows and hides the explorer), "Unsaved changes"
  while there are any, **Download**, and the save buttons.
- **Explorer** (`Explorer`), on the left: the agent's folder as a tree. Folders fold open and closed, and the
  top-level entries are labelled with their ICM layer. In each folder, files are listed before subfolders.
  Drag its right edge (`ExplorerResizer`) to change its width, or focus the edge and use ← →; a double click
  resets it. The width is remembered (`mula.agent-explorer-width`) and kept between 180px and 560px, always
  leaving the editor at least 320px (`services/layout.ts`). Hide it with «, **Files**, or ⌘B / Ctrl+B. The
  choice is remembered (`mula.agent-explorer` in `localStorage`). Files not saved yet are in italics: a new
  agent's files are previewed from `POST /api/inventory/agents/check`, which returns the files Mula would
  write as well as the validator's findings.
- **Editor area**: tabs. **Configuration** is always open. A file opens in its own tab (`FileView`), where a
  saved text file can be edited and saved (`PUT /api/inventory/agents/<name>/file`). Editing files is off
  while configuration changes are unsaved.

## Configuration

The configuration reads in a centered column (wider on the Stages tab, for its cards). At its top, the
agent's header (`AgentHeader`, `services/overview.ts`): its picture (the same as its card under Your agents),
its name, Ready, Draft or Needs fixing with the date it was saved, and **Add to project** for a Ready agent,
which lists the account's projects and copies the saved agent into the one chosen
(`POST /api/inventory/workspaces/<name>/add` with that project's header; `AddToProject`). Under it, the
stages in one row: a stage opens the Stages tab with its details open, and **Edit** opens the tab.

A saved agent's page shows its structure: four sectors. A header over them (`ConfigNav`,
`services/sectors.ts`) shows one at a time; the sector is kept in the URL's hash (`#stages`), and ← → move
between them. A sector with something to fix shows how many beside its name, and a blocked save opens the
first one.

- **Agent**: the agent's name (its title), the folder name (made from the name unless edited) and the
  description, what it does and when to use it. The description is written once: it is `SKILL.md`'s
  `description`, and for an agent this page writes it also opens `AGENTS.md` (Layer 0) and `SKILL.md`'s
  body (`compose.intro`; an older agent with a separate purpose has it replaced by the description on its
  next save here). Layer 1 (`CONTEXT.md`) is written from the stages: its task table lists them in folder
  order. An agent that already has a routing overview sentence in `CONTEXT.md` keeps a box to edit it; new
  agents don't get one. Changing the folder name renames the agent: the address changes and the version
  carries on.
- **Stages** (Layer 2, `StageBoard`): one small card per stage, left to right in run order: its number,
  name, a one-line summary and what it reads, does and writes, in counts. Drag a card to change the order;
  folder numbers follow. Click a card to open its details below the row (`StageDetails`): name and
  summary, then folding sections for what it reads (from you, a reference file, or an earlier stage's
  output), its steps, what it writes, and its own reference files, with ← → and **Delete stage**. The
  last card, **Add stage**, adds one and opens it.
- **Shared files** (Layer 3, `FileList`): files every stage can read, added, renamed, edited and deleted
  here for any agent with stage cards. Layer 4 (run outputs) has nothing to configure.
- **Deployment** (work in progress): for now, Mula's check, the validator's findings.

How a saved agent is edited depends on how its files read back (`mode` in `AgentConfigPage`):

- **Whole agent**, for agents in this page's shape (`spec` in the detail, read back exactly by
  `editable_spec` in `server/src/features/icm/compose.py`, and `fromSpec` here): every field, and stages can
  be reordered, added and deleted. Saved at once (`PUT /api/inventory/agents/<name>`), renaming if the folder
  name changed.
- **Stage by stage**, for any other agent with stages, such as the Catalogue's agents with their
  questionnaires and `resources/` folders. Stages can be reordered, added, deleted and changed; one save
  sends them all (`PUT /api/inventory/agents/<name>/stages`, `stagePlan`): each saved stage by its folder,
  new ones without, and the shared files as a set when they changed (`with_shared` in `compose.py`; other
  files under `shared/` stay). The server renumbers kept folders, keeping their names (`03-spec` moved first is
  `01-spec`), rewrites every mention of them in the agent's files, leaves stages that didn't change as they
  were, and validates the result before saving it as one new version. Outputs keep their saved file names
  and format text (`fromStages`). A stage can also read the agent's other files by path (`other_files` in
  the detail, such as `resources/platforms.md`), listed under "Elsewhere in this agent". A stage the cards
  can't show exactly (the Video Editor's build stage writes a whole folder) is a card that can be moved and
  deleted, and opens its `CONTEXT.md` (`asFile`). The name, folder name and description are saved with
  `PUT /api/inventory/agents/<name>/identity`.
- **Files**, for an agent whose stages can't be drafted at all: the stages are edited as files.

The folder name `new` is reserved, since `/agents/new` is this page.

## Draft

`services/draft.ts` holds the draft and is pure, so it is tested with `node --test`. Stages, outputs and files
have stable ids: a Layer 4 input names its stage and output by id, so moving a card never rewires it. An
input left reading a stage that now comes later is reported on its card (`wiringProblems`) until it is
fixed. `toSpec` turns ids into the positions and file names the server takes
(`server/src/features/icm/compose.py`, which writes the files).

A new agent's draft is kept in `localStorage` (`mula.agent-builder.draft`) while signed in, restored only if
it has the shape this page writes, and cleared on save or **Discard draft**.

## Design

The builder styles its layout only. The parts every panel uses live in `src/common/styles/globals.css` under
"Shared controls", built on the global tokens: `.pill` (small label chips), `.count` (the ink count badge),
`.field` (inputs, selects and textareas; `.field-tall` for a long one), `.notice` (boxed messages, with
`.notice-strong` and `.notice-quiet`), `.muted` (quiet text), plus the existing `.account-toggle` for outlined
buttons and `.text-button` for links. Add a new shared look there, not as a copy in a feature's CSS.

## Tests

`tests/draft.test.mjs`, `tests/wizard.test.mjs` and `tests/overview.test.mjs` (`npm test`). The server side: `server/src/features/icm/tests/test_compose.py` and the
agent builder tests in `test_routes.py`.
