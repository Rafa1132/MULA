# Stage 01: Collect

Read the customer messages and sort each one by topic.

## Inputs

| Layer | Source | File/Location | Section/Scope | Why |
|-------|--------|---------------|---------------|-----|
| user | Owner | `(conversation)` | The customer messages, pasted or attached | The raw messages |
| 3 | Reference | `shared/shop.md` | Full file | Shop name and policies |

## Process

1. Ask for the messages if the owner has not given them.
2. Give each message a number, keep the customer's words, and tag one topic: order status, delivery, return or refund, product question, complaint or other.
3. Mark a message urgent when the customer is angry, mentions a payment problem or a deadline.
4. Do not answer anything yet.
5. Save the list to output/.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Messages | `output/[run-slug]-messages.md` | Table: number, customer, message, topic, urgent |
