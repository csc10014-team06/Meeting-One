# D20 plan 2 — Export confirmed tasks to Notion; flags after export

Decision: `docs/decisions.md` D20 (2) and (3). Status: plan, not started. One owner (Notion setup + backend); the plan 3 owner reviews the contract changes.

## Goal
After the host confirms a meeting, every approved task is sent **once, one-way** to the team's Notion database.
From then on Notion is where people track their work. In MeetingOne the task is read-only and shows a link to its
Notion page. If an assignee sees a problem in Notion, they flag the task in MeetingOne; the host fixes it in Notion
and marks the flag resolved.

Lifecycle: `draft -> (host reviews/edits, D13) -> confirmed -> exported (read-only, can be flagged)`.

## What the user sees (acceptance criteria)
1. Host clicks confirm on the review page (same rules as today: no draft left, every kept task has an assignee).
   The meeting shows "Đang chuyển sang Notion…" and then "Đã chuyển N việc sang Notion".
2. Each exported task shows "Mở trong Notion" (link). Edit buttons are gone for exported tasks.
3. If Notion fails for some tasks, the host sees "K việc chưa chuyển được" with the reason and a Retry button. Retry
   only sends the tasks that are not exported yet (never duplicates).
4. In Notion the team database has one page per task with assignees, deadline (with time), the original deadline
   words, the evidence quotes and a link back to the meeting in MeetingOne.
5. "Việc của tôi" lists my exported tasks (read-only, link to Notion, my flag if any). No To do / In progress / Done.
6. On an exported task I am assigned to, I can "Báo vấn đề" (flag): reason + optional note (+ optional suggested
   person). I can withdraw my own open flag.
7. The host (or project owner) sees open flags on "Cần xử lý", opens the task in Notion, fixes it there, then clicks
   "Đã xử lý trong Notion" with an optional reply. The flagger gets a bell notification with the reply.
8. A task that is not exported yet cannot be flagged (before confirm the host edits it directly, as today).

## Notion setup (once)
- Create an internal integration in the team workspace; copy its token. Create the database below and share it with
  the integration ("Connections"). The workspace must be private to the team (D06: quotes are personal data).
- `.env` keys (names in `.env.example`, values never committed): `NOTION_TOKEN`, `NOTION_DATABASE_ID`,
  `NOTION_VERSION` (pin one API version; check the docs when coding — with `2025-09-03` the parent is a
  `data_source_id`, with `2022-06-28` it is `database_id`), `NOTION_MODE=auto|fake|real`
  (auto = real when token + database id are set, else fake), `APP_BASE_URL` (for the link back; on the shared server
  the tunnel URL, D18).

### Database properties
| Property | Notion type | Value |
|---|---|---|
| Name | title | task title (cut at 2000 chars) |
| Assignees | multi_select | display names of every assignee (accounts and guests, D16/D17) |
| Deadline | date | `deadline` with time and `time_zone` = meeting timezone; empty when `null` (rule 6) |
| Deadline text | rich_text | `deadline_text` as said in the meeting |
| Status | status | Notion's own; the app sets nothing (Notion default "Not started") |
| Meeting | rich_text | meeting title + date |
| Project | select | project name, empty if none |
| Evidence | rich_text | `seg_0012: "quote"` lines (each text object <= 2000 chars) |
| Confidence | number | AI confidence or empty; display only (rule 2) |
| MeetingOne link | url | `{APP_BASE_URL}/meetings/{meeting_id}?tab=tasks&task={task_id}` |
| MeetingOne ID | rich_text | `{meeting_id}/{task_id}` — used to find an existing page (idempotency) |
The page body repeats each evidence as a quote block (`seg_xxxx` + quote) so it is readable without opening the app.

## Design
### Data model (migration `0009_notion_export`, see "Working in parallel")
- `tasks`: add `notion_page_id TEXT NULL`, `notion_url TEXT NULL`, `exported_at TEXT NULL`, `export_error TEXT NULL`.
- `meetings`: add `export_state TEXT NULL` — `null` (not confirmed) | `pending` | `done` | `partial` | `failed` | `fake`.
- `task_assignees.work_status / progress_note` columns stay in the table (no risky SQLite column drop) but are no
  longer read or written. Old flag resolutions (`kept`, `edited`, …) stay as history; new ones use `resolved`.

### Export job
- `backend/services/notion.py`: `NotionClient` protocol (`find_page(external_id)`, `create_page(props, children)`);
  `HttpNotionClient` (httpx, `Authorization: Bearer`, `Notion-Version`, timeout 20 s; on 429 wait `Retry-After`,
  at most 3 tries; ~3 requests/s) and `FakeNotionClient` (fake ids, URL to a placeholder, state `fake`, labelled
  "Xuất thử (không gửi Notion)" in the UI, D07).
- `backend/services/export_notion.py`: `export_meeting(s, meeting_id, client)`:
  for each task with `review_status = approved` and `notion_page_id IS NULL`:
  1. `find_page("{meeting_id}/{task_id}")` — if a page exists (crash after create, before save), adopt it;
  2. otherwise `create_page(...)`; 3. save `notion_page_id`, `notion_url`, `exported_at`, clear `export_error`;
  commit **per task**, so a crash never loses a created page id. A failure stores a short `export_error` (never the
  token) and continues with the next task. At the end set `export_state` = `done` / `partial` / `failed`.
- Run it on the existing `JobRunner` pool: `JobRunner.submit_export(meeting_id)`, called at the end of
  `POST /meetings/{id}/confirm` (after commit). Confirm still answers at once; the export runs in the background.
- Startup `recover()`: meetings with `export_state = pending` are re-queued (safe: idempotent).
- `POST /meetings/{id}/export/notion/retry` (host only, `export_state in (partial, failed)`) re-queues the job.
- Notion never receives audio. It receives titles, names, deadlines, quotes and meeting titles only.

### Read-only after export
- `PATCH /meetings/{id}/tasks/{task_id}`, task delete/reject, assignee changes, `PATCH .../assignees/guest/{id}`:
  409 `"the task is in Notion: change it there"` when `exported_at` is set.
- Segment text edits after confirm stay allowed (transcript fixes), but do not change Notion (no sync, D20).
- `POST /meetings/{id}/tasks` (add task) after confirm: refused (409); missed work is added in Notion.

### Remove the in-app task manager (D15 board, D17 work status)
- Remove `PATCH /me/tasks/{meeting_id}/{task_id}` (work status/progress note) and
  `PATCH /meetings/{id}/tasks/{task_id}/assignees/guest/{guest_id}`; remove the `task_done` notification; confirm no
  longer sets `work_status = todo`.
- `GET /me/tasks`: drop `status` columns/counts; return my approved tasks with `notion_url`, `exported_at`, my open
  flag, meeting and project; filters `project_id`, `flag=open`.
- `backend/api/work.py`: remove `column()` / work-status logic; keep `open_flags()` and the item builder.
- `GET /projects/{id}/overview`: replace per-member todo/done counts with: tasks per member (total, exported,
  open flags), meetings, upcoming plans (plan 1), latest summaries. `can_resolve_flags` stays.

### Flags (changed)
- `POST /me/tasks/{m}/{t}/flag`: only when the task is exported and I am an account assignee; else 409 / 404.
  Reasons stay (`not_my_task`, `wrong_description`, `wrong_deadline`, `not_a_task`, `blocked`, `other`);
  `note` and `suggested_user_id` stay. Withdraw stays.
- `POST /flags/{id}/resolve`: body `{reply?: string <= 500}` only. Sets `resolution = "resolved"`, notifies the
  flagger (`flag_resolved {task_title, by, reply}`). The keep/edit/reassign/remove actions are removed: the app never
  changes the task after export.
- `GET /flags`: unchanged shape, plus `notion_url` on each task so the host can jump straight to Notion.
- Guests cannot flag (D16, unchanged). Several assignees can each flag (D17, unchanged).

### Contract
- `docs/openapi.yaml` 0.3.0 -> 0.4.0 (shared with plan 1): task fields `notion_url`, `exported_at`, `export_error`;
  meeting `export_state`; the retry endpoint; new `/me/tasks` shape; new resolve body; removed endpoints.
- `docs/api-contract.md` "Tasks after confirm" section. `tasks.schema.json` (AI output) does **not** change.
- `backend/services/notify.py` docstring: remove `task_done`, `task_reassigned`, `task_edited`; update `flag_resolved`.

## Tests (offline, no Notion key)
- `backend/tests/test_notion_export.py` with `FakeNotionClient` and a scripted client:
  confirm -> all approved tasks exported, rejected tasks not; second run exports nothing (idempotent);
  page found by `find_page` is adopted, not duplicated; one task fails -> `partial` + `export_error`, retry exports
  only that task; 429 then success; error message never contains the token; startup recovery re-queues `pending`.
- `HttpNotionClient` with a mocked httpx transport: headers, property mapping (deadline with `time_zone`, null
  deadline -> no date, multi-assignee multi_select, 2000-char cut).
- Read-only: edit/add/delete/assignee change on an exported task -> 409.
- Flags: flag before export -> 409; flag by non-assignee -> 404; guest cannot flag; resolve with reply notifies;
  old actions rejected (422).
- Update `test_review.py`, `test_projects.py`, `test_e2e_flow.py`, `test_contract.py` for the removed work status.
- Manual (real Notion, once): confirm the demo meeting, check pages and properties in Notion, flag as a member,
  resolve as host.

## Working in parallel
The three plans run at the same time, one owner each. Shared rules (same text in all three plans):
1. **Contract first, in one PR.** The plan 1 and plan 2 owners write both contract changes (`docs/openapi.yaml`
   0.4.0, `docs/api-contract.md`) in one PR; the plan 3 owner reviews it. Backend and frontend coding start when it is
   merged (aim: day 1). The Figma work of plan 3 does not wait for it.
2. **One integration branch `d20`.** Every plan merges into `d20`, not into the main branch. `d20` goes to the main
   branch only when all three plans are in and the flow "plan -> upload -> review -> confirm -> Notion -> flag ->
   resolve" works. Reason: plan 2 removes endpoints the current task board uses, so plan 2 without plan 3 breaks the app.
3. **Migrations:** plan 1 is `0008`, plan 2 is `0009`. Whoever merges second sets their `down_revision` to the other
   one's revision, so there is only one head (`test_migrations.py` checks it).
4. **Shared files** (`backend/services/notify.py`, `backend/settings.py`, `.env.example`, `docs/test-checklist.md`):
   only add lines; do not reorder or reformat them, so merges stay simple.
5. **Cross-plan piece:** "upcoming planned meetings" on the project overview needs plan 1's table. Plan 2 leaves it
   out; whoever merges into `d20` last adds it.

## Steps (one owner)
This plan is one person's job: Notion setup, backend and tests. The screens are in plan 3.
1. Write the contract changes (`openapi.yaml`, `api-contract.md`); the plan 3 owner reviews them before coding.
2. Notion workspace, integration and database with the properties above; `.env` on the host.
3. Read-only rules, remove the work-status/board endpoints, new `/me/tasks`, flags change, project overview;
   update the existing tests.
4. `services/notion.py` + `services/export_notion.py` + job + retry endpoint, with `test_notion_export.py`.
5. Manual run on real Notion; add the result to `docs/test-checklist.md`.
Output: one backend PR into `d20`, `python -m pytest -q` passing.

## Demo safety
- `NOTION_MODE=fake` for rehearsal without network; the UI labels it. Before the real demo: run one real export on
  the shared server and keep the Notion tab open. If Notion is down on demo day, switch to fake and say so (D07).

## Out of scope
Reading anything back from Notion, updating Notion pages after export, deleting Notion pages when a meeting is
deleted (the meeting delete dialog says the Notion pages stay), per-user Notion accounts, other tools (Trello, Jira).
