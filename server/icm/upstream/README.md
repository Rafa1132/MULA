# ICM upstream (vendored)

A verbatim copy of part of [RinDig/Interpretable-Context-Methodology](https://github.com/RinDig/Interpretable-Context-Methodology) by Jake Van Clief (MIT, see `LICENSE`), at the commit in `revision.txt`:

- `_core/`: the ICM conventions, placeholder syntax and templates.
- `workspaces/workspace-builder/`: the workspace that builds workspaces.

These files are reference material and are never edited here. Mula's own files built on them:

- `../harness/`: Mula's built-in workspace harness (copied into each project as `.mula/harness/`), adapted from `workspaces/workspace-builder/`. Its `references/icm-conventions.md` + `icm-conventions-2.md` (`CONVENTIONS.md` split at "## Pattern 8" to stay under 200 lines each), `references/placeholder-syntax.md` and `references/templates/questionnaire-template.md` are verbatim copies of the `_core/` files (a test keeps them identical).
- `../project/`: the `AGENTS.md` and `CLAUDE.md` written into every project folder.
- `../legacy/agent-builder.sha256`: hashes of the old shipped Agent Builder, so Mula removes an untouched copy from projects.

## Updating

1. Pick the new commit and replace these files with the ones from that commit (`gh api repos/RinDig/Interpretable-Context-Methodology/contents/<path>?ref=<commit>`).
2. Write the commit to `revision.txt`.
3. Copy the three verbatim files into `../harness/references/` again (split `CONVENTIONS.md` at "## Pattern 8" again) and review `../harness/` against any changes in `workspaces/workspace-builder/`.
4. Run the `features/icm` tests.
