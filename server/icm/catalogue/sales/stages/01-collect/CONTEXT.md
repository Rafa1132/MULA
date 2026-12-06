# Stage 01: Collect

Read the orders the owner gives and tidy them into one table.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| user | Owner | `(conversation)` | An orders export (CSV, spreadsheet or pasted rows) and the period it covers | The raw orders |
| 3 | Reference | `shared/shop.md` | Full file | Currency and shop name |

## Process

1. Ask for the orders export and the period it covers, if the owner has not given them.
2. Keep one row per order line: date, order id, customer, product, quantity, line total.
3. Drop cancelled and refunded orders, and say how many were dropped.
4. If a column is missing, ask once; otherwise note what was assumed.
5. Save the table to output/.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Orders | `output/[run-slug]-orders.md` | Markdown table, plus a short note of what was dropped or assumed |
