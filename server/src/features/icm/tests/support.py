"""A small, valid three-stage workspace (ICM Layers 0 to 3) written into a temp folder, for tests to break on purpose."""

from pathlib import Path

SKILL = """---
name: {name}
description: Writes a weekly sales report from last week's orders.
---

# Weekly Sales Report

Turns last week's orders into a short report.

## Routing

| Task | Go To |
|------|-------|
| Collect | `stages/01-collect/CONTEXT.md` |
"""

AGENTS = """# Weekly Sales Report

Layer 0: where you are. Turns last week's orders into a short report.

## Routing

| Task | Go To |
|------|-------|
| Collect | `stages/01-collect/CONTEXT.md` |
"""

ROUTING = """# Weekly Sales Report

## Task Routing

| Task Type | Go To | Description |
|-----------|-------|-------------|
| Collect | `stages/01-collect/CONTEXT.md` | Gathers the orders |
"""

COLLECT = """# Stage 01: Collect

Gather last week's orders.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| user | Owner | `(conversation)` | The week | Which week |
| 3 | Reference | `shared/shop.md` | Full file | Shop facts |

## Process

1. Ask for the orders.
2. Save to output/

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Orders | `output/[run-slug]-orders.md` | Table |
"""

ANALYSE = """# Stage 02: Analyse

Find what changed.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `01-collect/output/[run-slug]-orders.md` | Full file | The orders |
| 3 | Reference | `stages/02-analyse/references/rules.md` | Full file | What counts as a change |

## Process

1. Compare with the week before.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Findings | `02-analyse/output/[run-slug]-findings.md` | Bullets |
"""

REPORT = """# Stage 03: Report

Write the report.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `02-analyse/output/` | Full folder | The findings |

## Process

1. Write it.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Report | `output/[run-slug]-report.md` | Markdown |
"""

QUESTIONNAIRE = """# Setup

### Q1: What is your shop called?
- Placeholder: `{{SHOP_NAME}}`
- Files: `shared/shop.md`
- Default: My shop
"""


def make_workspace(root: Path, name: str = "weekly-sales-report") -> Path:
    """Writes the workspace to root/<name>/ and returns its folder."""
    folder = root / name
    files = {
        "SKILL.md": SKILL.format(name=name),
        "AGENTS.md": AGENTS,
        "CLAUDE.md": "@AGENTS.md\n",
        "CONTEXT.md": ROUTING,
        "stages/01-collect/CONTEXT.md": COLLECT,
        "stages/02-analyse/CONTEXT.md": ANALYSE,
        "stages/02-analyse/references/rules.md": "# Rules\n\nA change is 10% or more.\n",
        "stages/03-report/CONTEXT.md": REPORT,
        "shared/shop.md": "# Shop\n\nThe shop is {{SHOP_NAME}}.\n",
        "setup/questionnaire.md": QUESTIONNAIRE,
    }
    for relative, text in files.items():
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return folder


def replace_in(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{old!r} not in {path}"
    path.write_text(text.replace(old, new), encoding="utf-8")
