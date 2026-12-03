# Operator (server)

The project chat endpoint. Every turn is answered by Claude Code (see `features/claude_code`), or,
with Mula Connect on, by the sender's own coding agent (see `features/connect`).

## Request flow (`POST /api/agents/operator/chat`)

1. Resolve the account and project. If the request supplies a `session_id` other than the
   project's `conversation_id`, return 403.
2. A member (not owner or editor) may only use the `plan` permission mode.
3. With a `workspace`, a new chat is created for that workspace's run or build (`features/icm`).
4. **CSV:** if `csv_file` is present, it is parsed with `prepare_csv` and the whole parsed table is
   appended to the message, marked as untrusted data.
5. The turn starts, streamed (NDJSON) or as a single reply, and the reply is saved in the chat.

## CSV parsing (`csv_files.py`)

Uses only the Python standard library. Handles a UTF-8 BOM, quoted and multi-line cells, and comma, semicolon, tab or pipe delimiters. Blank headers become `Column N` and duplicates get suffixes like `Sales (2)`. All rows must have the same number of columns. It adds missing-value counts and exact sum/min/max for plain numeric columns.

Limits are **50 KB, 500 rows, 40 columns, 2,000 characters per cell, and 24,000 characters of prepared context**. Files over a limit are rejected, never sampled. The original file isn't stored.

## Files

| File | Purpose |
|---|---|
| `routes.py` | Chat endpoint and streaming wrapper |
| `csv_files.py` | `CsvFile` model and `prepare_csv`, shared with Forecasting |
| `tests/` | `test_csv.py` |
