# Notion export: setup and how it works

D20 plan 2. When the host confirms a meeting, its approved tasks are sent **once, one way** to the team's Notion
database. From then on a task is changed in Notion; in the app it is read-only and can be flagged. API: contract 0.4.0
(`docs/api-contract.md`, "v0.4"). The screens are D20 plan 3.

## Set up Notion (once)
1. Use a Notion workspace that is **private to the team**: evidence quotes are personal data (D06).
2. Create an internal integration in that workspace. It needs to read, insert and update content; it needs no user
   information. Copy its secret.
3. Create a database with exactly the properties below (same names, same types).
4. Open the database, "..." > "Connections", and add the integration. Without this Notion answers 404.
5. On the host machine, fill in `meetingone/.env` (never in Git, a chat or an issue):

| Key | Value |
|---|---|
| `NOTION_TOKEN` | the integration secret |
| `NOTION_DATABASE_ID` | the 32 characters in the database URL, before `?v=` |
| `NOTION_MODE` | `auto` (default): real when both keys above are set, else fake; `real`; `fake` (nothing is sent); `off` |
| `NOTION_VERSION` | `2026-03-11` (default). Must be `2025-09-03` or newer |
| `NOTION_EXPORT_EMAILS` | hosts whose meetings may be exported, comma-separated. Empty = every host |
| `APP_BASE_URL` | address used in the links back to the app. Empty = `SHARE_URL`, else `http://127.0.0.1:8000` |

Restart the server after a change. The start-up log says `Notion export: REAL` or `FAKE`.

- One token serves the whole server, so every confirmed meeting lands in the team's database. If people outside the team
  can sign up, fill in `NOTION_EXPORT_EMAILS`.
- A quick tunnel gets a new address on every start, so links already in Notion stop working. Use the named tunnel (D18).

### Database properties
| Property | Notion type | What the app writes |
|---|---|---|
| Name | Title | task title |
| Assignees | Multi-select | display names of all assignees. Notion allows no commas, so they become spaces |
| Deadline | Date | date and time in the meeting's time zone; empty when unknown |
| Deadline text | Text | the words said in the meeting |
| Status | Status | never written: Notion owns it |
| Meeting | Text | meeting title and date |
| Project | Select | project name, empty when there is none |
| Evidence | Text | one line per quote: `seg_0012: "..."` |
| Confidence | Number | AI confidence, for display only (rule 2) |
| MeetingOne link | URL | link to the task in the app |
| MeetingOne ID | Text | `{meeting_id}/{task_id}`. **Do not edit or delete it**: it prevents duplicates |

The page body repeats each quote as a quote block.

## What happens on confirm
1. `POST /meetings/{id}/confirm` stores a `notion_exports` row (`pending`) in the same transaction; the job is queued
   once that transaction commits. The confirm answers at once and never depends on Notion. Only the confirm starts an
   export: a script that sets `review_state` itself sends nothing.
2. A background thread of its own sends the tasks one by one and saves each page id before the next task.
3. The final state is stored:

| State | Meaning |
|---|---|
| `pending` | queued or running; continues after a server restart |
| `done` | every approved task has a page |
| `partial` / `failed` | some / no tasks were sent; the reason is in the `error` columns |
| `fake` | the fake client ran, nothing was sent (D07) |
| `skipped` | the host is not in `NOTION_EXPORT_EMAILS` |

**No duplicates:** a task with a page is never sent again, and before creating anything the app asks Notion which pages
of this meeting exist. Remaining risk: Notion created a page but its answer was lost, and a retry comes before the new
page shows up in Notion's search.

## A task that keeps failing
The host sees the reason on the task (`export_error`) and on the meeting.
- Most errors are about the setup: a property missing or with another type, the integration not in "Connections", a
  wrong key. Fix it in Notion or `.env`, then Retry. Only the missing tasks are sent.
- If Notion refuses the content of one task, create its page by hand in the database. The app then still shows that
  task as "not in Notion" (it cannot be flagged); everything else works.

## Retry, or export an older meeting
The host retries from the app (`POST /meetings/{id}/export/notion/retry`, for `partial` / `failed`, or `fake` once the
keys are set). On the host machine, in `meetingone/` with the venv active:
```
python -m backend.services.export_notion <meeting_id>
```
It sends only what is missing. It also exports meetings confirmed before this feature, meetings exported with the fake
client, and `skipped` ones: whoever runs it on the host decides that. The meeting id is in the app's address bar.

**One run at a time.** Retry and the command line first set the export to `pending` with a single conditional UPDATE;
if another run already holds it, they refuse ("queued or running"), so the same pages are never created twice. Do not
restart the server while the command runs: at start-up the server takes over every `pending` export. If the command
crashes, it marks the export `failed`.

**Deleting a meeting** is allowed while its export is `pending`. The job stops at the next task, so at most one more
page can appear in Notion; pages already in Notion are kept (one way). Blocking the delete instead could lock a meeting
for good when the export never runs (for example `NOTION_MODE` switched to `off`).

## Differences from the D20 plan 2 text
- Export data lives in two tables of its own (`notion_exports`, `notion_task_pages`, migration `0009`), not in new columns
  of `tasks` and `meetings`. Migration `0010` lets a flag be `resolved`.
- The export runs on a single-thread pool of its own, not on the JobRunner's pool: a slow Notion (up to 60 s waits on
  429) never holds up a transcription, and a long recording never delays an export.
- `Meeting.export_error` and the retry of a `fake` export are additions; `notion_url` is null for fake pages.
- `NOTION_EXPORT_EMAILS`, `NOTION_MODE=off` and the `skipped` state are additions.
- The client uses `requests`, which the project already depends on, instead of `httpx`.

## Flags after the export
A member who sees a problem with their task flags it in the app ("Việc của tôi"); only tasks in Notion can be flagged.
The host (or project owner) fixes the task in Notion, then resolves the flag with an optional reply. The app never
changes the task.

## Not in this part
The screens (D20 plan 3): "Đang chuyển sang Notion…", "Mở trong Notion", the "Xuất thử" label, the Retry button, the
new resolve form. "Upcoming planned meetings" on the project page waits for plan 1.
