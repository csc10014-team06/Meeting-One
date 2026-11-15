---
description: Validate transcript/tasks JSON against the official schemas (docs/schemas)
argument-hint: "[file.json ...]  (default: data/samples/*.json)"
allowed-tools: Bash(python:*), Bash(python3:*), Bash(cd:*)
---
In `meetingone/`, for each file in `$ARGUMENTS` (default `data/samples/*.transcript.json` and `*.tasks.json`,
skipping `legacy/`), validate with `jsonschema` against `docs/schemas/transcript.schema.json` or `tasks.schema.json`.
Also check the team rules that the schema cannot catch:
- Every `evidence.segment_id` exists in the transcript with the same `meeting_id`; `quote` is a verbatim substring of the segment text.
- `start_ms < end_ms`, segment_id looks like `seg_\d{4}` and is not duplicated.
- If a `status` field exists, a new task must be `Draft`; `deadline` is null or `YYYY-MM-DDTHH:MM`; `deadline_text` is present when there is a deadline.
Report a table: file | schema OK? | rule errors. Do not modify files.
