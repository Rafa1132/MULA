# Stage [NN]: [Stage Name]

[One sentence: what this stage does.] Last updated: [YYYY-MM-DD]

## Inputs

<!-- List every file the agent needs, and which sections. The Layer column says where a path
     starts: 3 = the workspace folder, 4 = this run's folder, user = given in the chat. -->

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `[NN-prev]/output/[run-slug]-[artifact].md` | Full file | The artifact to work from |
| 3 | Reference | `stages/[NN-this]/references/[example].md` | "[Relevant Section]" | What it provides |
| user | Owner | `(conversation)` | [What to ask for] | [Why] |

## Process

<!-- Numbered steps. Each step is one concrete action, specific enough that two agents
     following them would produce structurally similar outputs. -->

1. Read the input artifact from the previous stage
2. [Step two]
3. [Step three]
4. Save to output/

## Checkpoints

<!-- Where the agent pauses for the owner before continuing. Delete this section if the
     stage runs straight through. -->

| After Step | Agent Presents | Human Decides |
|------------|---------------|---------------|
| [step #] | [what to show] | [what to choose] |

## Audit

<!-- Checks run after the process and before writing output. Delete if none apply. -->

| Check | Pass Condition |
|-------|---------------|
| [Check name] | [What "passing" looks like] |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| [Name] | `output/[run-slug]-[type].md` | [Description of the format] |

<!-- Target: keep this file under 80 lines. -->
