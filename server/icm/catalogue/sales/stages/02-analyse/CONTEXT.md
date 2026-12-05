# Stage 02: Analyse

Find what sells, which customers are worth a follow-up, and which products sell together.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| 4 | Previous stage | `01-collect/output/[run-slug]-orders.md` | Full file | The tidy orders |
| 3 | Reference | `stages/02-analyse/references/rules.md` | Full file | Thresholds and definitions |

## Process

1. Total sales and order count for the period.
2. Top five products by sales, with their share of the total.
3. Customers to follow up, using the rule in the references.
4. Product pairs often bought in the same order, using the rule in the references.
5. Save the findings to output/. Use only numbers from the orders; never estimate.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Findings | `02-analyse/output/[run-slug]-findings.md` | Short sections with tables |
