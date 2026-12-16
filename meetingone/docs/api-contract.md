# MeetingOne API contract (v0.2)

Machine-readable version: [`openapi.yaml`](openapi.yaml) (OpenAPI 3.1). Base URL: `http://localhost:8000/api/v1` (localhost MVP).

**Source of truth:** [`schemas/transcript.schema.json`](schemas/transcript.schema.json) and [`schemas/tasks.schema.json`](schemas/tasks.schema.json).
Transcript and task bodies are exactly those formats. Anything marked **PROPOSED** is not in the schemas and needs team confirmation.

Conventions: JSON (UTF-8); times in **milliseconds** (`start_ms`, `end_ms`, `duration_ms`); dates `YYYY-MM-DD`;
timestamps `date-time` (ISO 8601); audio is expected to be **Vietnamese** (`audio.language` = `"vi-VN"`).
AI only creates **drafts**; `confidence` is display-only. Segment IDs (`seg_0001`) are stable.

## Endpoints

| Method | Path | Returns | Owner |
|---|---|---|---|
| POST | `/meetings` | Upload audio (multipart), starts processing. `202` + Meeting | M.Nhật (API) / N.Nhật (ASR+diarization) |
| GET | `/meetings` | Paginated list of meetings | M.Nhật |
| GET | `/meetings/{id}` | Meeting | M.Nhật |
| GET | `/meetings/{id}/status` | Status + progress | M.Nhật |
| GET | `/meetings/{id}/transcript` | `transcript.schema.json` | N.Nhật (content), M.Nhật (timestamp merge, serving) |
| GET | `/meetings/{id}/summary` | Summary text (PROPOSED wrapper) | Truyền |
| GET | `/meetings/{id}/tasks` | `tasks.schema.json` document (+ `status` per task) | Truyền (extraction), M.Nhật (storage) |
| GET / PATCH | `/meetings/{id}/tasks/{task_id}` | One task / edit, approve, reject | M.Nhật |
| GET | `/meetings/{id}/speakers` | `speakers[]` from the transcript | N.Nhật / M.Nhật |
| PUT | `/meetings/{id}/speakers/{speaker_id}` | Name a speaker (maps "Speaker 1" to a member) | Truyền (identification logic) + M.Nhật |

Ownership follows `CLAUDE.md`: **N.Nhật** = transcription/diarization (`ai/speech`); **Truyền** = speaker identification + LLM summary/tasks (`ai/llm`);
**M.Nhật** = HTTP API, database, timestamp merge. Long supports the backend.

## v0.2 additions (technical plan 15/11, D11)

Every endpoint except `GET /health`, `POST /auth/signup` and `POST /auth/login` needs the session cookie
`mo_session` (HttpOnly, SameSite=Lax, 14 days). Without it: `401 unauthenticated`. A meeting you do not take part in
answers `404`; host-only actions answer `403 forbidden` to participants. New error codes: `unauthenticated` (401),
`forbidden` (403), `conflict` (409), `rate_limited` (429).

| Method | Path | Does |
|---|---|---|
| POST | `/auth/signup` | `{email, password, full_name, display_name, nicknames[]}`; creates the user and signs in (`201`) |
| POST | `/auth/login` | `{email, password}`; same `401` for unknown email and wrong password; `429` after 5 failures in 10 min |
| POST | `/auth/logout` | Deletes the session (`204`) |
| GET, PATCH | `/me` | Profile; PATCH edits `full_name`, `display_name`, `nicknames`, `new_password` (+ `current_password`) |
| GET | `/users?q=` | Participant picker: `user_id`, `display_name`, `full_name`, `has_voice_sample`. Shared server (`private_directory`): only people you share a project/meeting with, or the exact e-mail typed in `q` |
| POST, GET, DELETE | `/me/voice-sample` | Multipart `file` + `consent=true`; 16 kHz mono WAV; `422` if shorter than 20 s |
| GET | `/me/voice-sample/audio` | Listen back to my own sample |
| GET | `/me/tasks` | My approved tasks of confirmed meetings, sorted by deadline; read-only since v0.3.1 (D20) |
| DELETE | `/meetings/{id}` | Host only; removes rows and files |

### Shared server (D18, proposed)
Settings in `.env` (all off on localhost). `GET /health` adds `signup_open` and `private_directory`.

| Situation | Answer |
|---|---|
| `SIGNUP_OPEN=false` | `POST /auth/signup` → `403 signup_closed` |
| Too many sign-up attempts from one IP (`SIGNUP_PER_IP_PER_HOUR`) | `429 rate_limited`, `details.retry_after_s` |
| Sign-in failures | locked per (e-mail, IP) after 5; per IP after `LOGIN_IP_MAX_FAILURES` → `429 rate_limited` |
| A user id you may not see (`PRIVATE_DIRECTORY`) in `member_ids`, `participant_ids`, project members | same `422` as an unknown user |
| Upload over a quota | `429 quota_exceeded`, `details: {quota, limit, used, retry_after_s}`; `quota` = `meetings_per_day`, `audio_min_per_day`, `server_audio_min_per_day`, `storage_mb` |
| Recording longer than `MAX_AUDIO_MIN` | `413 audio_too_long`, `details: {max_audio_min, audio_min}` |
| Host disk below `MIN_FREE_DISK_GB` (meeting upload, voice sample) | `507 server_storage_full` |
| Voice sample longer than `MAX_VOICE_SEC` | `422 invalid_request`, `details: {duration_ms, max_ms}` |
| Sign-up attempts per IP (`SIGNUP_PER_IP_PER_HOUR`) | every attempt counts, also `409` "already used" |
| POST | `/meetings/{id}/retry` | Re-queue a failed meeting (`reuse_raw`) |
| GET | `/meetings/{id}/audio` | Playback file (AAC m4a) with HTTP Range (`206`, `Content-Range`) |
| POST | `/meetings/{id}/speakers/confirm` | Checkpoint 1; starts summary + task extraction |
| PATCH | `/meetings/{id}/segments/{segment_id}` | Edit text only; `409` when a task quote would stop matching |
| POST | `/meetings/{id}/tasks` | Manual task, at least one evidence segment (rule 5) |
| POST | `/meetings/{id}/confirm` | Checkpoint 2; `409` lists draft tasks and kept tasks without an assignee (user or guest, D16) or with an unresolved AI name (D17) |
| POST | `/meetings/{id}/export/trello/retry` | Host; sends the tasks not in Trello yet (v0.4, D20) |

Changes: `POST /meetings` takes `participant_ids` (comma-separated, caller = host); `GET /meetings` lists only my
meetings; status gains `awaiting_speakers` (between `transcribing` and `summarizing`, `review_state = naming_speakers`);
`PUT /speakers/{speaker_id}` takes `{user_id}` or `{display_name}`; tasks gain `assignee.user_id`, `source`,
and each evidence item gains `start_ms`, `end_ms`, `speaker_id`, `text`.

Lifecycle: `queued -> diarizing -> transcribing -> awaiting_speakers` (host names speakers) `-> summarizing -> done`
(`review_state = in_review`, host approves/rejects/edits) `-> confirm` (`review_state = confirmed`, read-only, approved
tasks appear in "My tasks"). `failed` at any processing step, with Retry.

## v0.3 additions (contract PR: Search and Ask, parallel round)

Both endpoints exist from this contract PR on and answer `501 not_implemented` until their feature branch merges.
The frontend works against the MSW mocks (`VITE_MOCK=1`, `src/mocks/search.ts`, `src/mocks/ask.ts`) meanwhile.

| Method | Path | Does |
|---|---|---|
| GET | `/search?q=&limit=&offset=` | Transcript lines matching `q` (2-200 chars, plain words) in meetings I host or take part in. Page of `SearchHit`: `meeting_id`, `meeting_title`, `meeting_date`, `segment_id`, `speaker_id`, `speaker_name`, `start_ms`, `end_ms`, `snippet` = `[{text, hit}]` (plain text, `hit` parts drawn highlighted). Newest meeting first. |
| POST | `/meetings/{id}/ask` | `{question}` (1-500 chars). Answer `{found, answer, citations[{segment_id, quote, speaker_id, speaker_name, start_ms, end_ms}]}`. Every citation is checked (segment in this meeting, quote an exact substring); none valid -> `found: false`, `answer: null`. `409 not_ready` before the transcript, `429 rate_limited` over `ASK_MAX_PER_MIN`, `502 llm_failed` when Gemini fails. Nothing stored. |

Opening a moment of a meeting from either feature: call `useOpenSegment()` (`src/features/meetings/segmentLink.ts`)
inside the click handler. It plays the line and opens `/meetings/{id}?tab=transcript&seg={segment_id}`, which scrolls
to and marks that line.

## Export (minutes as Markdown / PDF)

| Method | Path | Does |
|---|---|---|
| GET | `/meetings/{id}/export.md?include=summary,tasks,transcript&lang=vi` | Download the minutes (biên bản) as `text/markdown` (attachment, file `bien-ban-<title>-<meeting_id>.md`). `include` defaults to `summary,tasks`; `lang` is `vi` (default) or `en`. Any participant may export. `409 not_ready` when summary/tasks are asked before `done`, or the transcript before it exists; `422` for an unknown section or language. |

Document: header table (date, duration, host, participants, project, status, exported at/by), then the sections in
the fixed order summary -> tasks (table + evidence with time, segment_id, speaker, quote) -> transcript. Rejected tasks
are left out, `confidence` is not exported, an unknown assignee/deadline is written as unknown (plus `deadline_text`).
A meeting the host has not confirmed starts with an "AI draft" banner (D02), demo/simulated data with a demo banner
(D07). User and LLM text is escaped. PDF: the frontend print page `/meetings/{id}/print?include=...` + the browser's
"Save as PDF"; the server has no PDF library.

## Guests and attaching a meeting to a project (D16)
A **guest** is a name only (someone at the meeting without an account): it can name a speaker and be a task assignee,
but gives **no access** (no login, no "My tasks", no notifications, no flags). Guests belong to one meeting.

| Method | Path | Does |
|---|---|---|
| POST | `/meetings/{id}/guests` | `{display_name}`; adds a guest, `201` + Meeting |
| DELETE | `/meetings/{id}/guests/{guest_id}` | Removes a guest, `204`; `404` if not a guest of this meeting |
| PUT | `/meetings/{id}/project` | `{project_id: int \| null}`; attaches the meeting to a project, `null` detaches; `200` + Meeting |

- Add/remove guests: host only (`403`), and only before confirm (`409 conflict` when confirmed).
- Guest names: stored Unicode **NFC** with whitespace collapsed, 1-60 characters, at most **20** guests per meeting.
  A name must contain a letter or digit and no invisible/control characters (Unicode categories Cc/Cf: zero-width
  space, bidi controls...). A name must be unique in the meeting, compared after NFC + Python `casefold()` (so a
  decomposed "ậ" equals the precomposed one), against every participant's `display_name`, `full_name`
  and nicknames, and against the other guests. `N.Nhật` and `M.Nhật` are different names. Breaking a rule: `422
  invalid_request` with `details.field = "display_name"` (+ `details.name` on a clash).
- Deleting a guest that is still an assignee (one of a task's `assignees`, D17) or a speaker name: `409 conflict`,
  `details: {task_ids: [...], speaker_ids: [...]}`.
- Upload: `POST /meetings` also takes the repeated form field `guest_names` (same rules; `details.field = "guest_names"`).
- Meeting gains `guests: [{guest_id, display_name}]` (always present, maybe empty).
- Task `assignee` gains `guest_id`: `{speaker_id, display_name, user_id, guest_id}`; at most one of `user_id` / `guest_id`
  is set; unknown assignee = both `null` (P02). `PATCH` task `assignee` takes `{user_id}`, `{guest_id}` or `null`
  (both ids -> `422`; a guest of another meeting -> `422`). `POST /meetings/{id}/tasks` takes optional `assignee_guest_id`.
  Since D17 a task has a list `assignees` (see below); `assignee` is its first entry and these single-assignee forms
  still work as a 1-item list.
- Speaker gains `guest_id`; `PUT /speakers/{speaker_id}` takes `{user_id}`, `{guest_id}` or `{display_name}` (one replaces
  the others; the speaker's tasks are renamed as before). A free-text `display_name` follows the same character rules
  (NFC, letter/digit, no Cc/Cf, max 60): `422`, `details: {field: "display_name"}`.
- Name matching (AI speaker/assignee names -> people) uses the same NFC + casefold; a participant always wins over a
  guest with the same name (a guest clashing with a participant renamed later is left out of the pipeline).
- Confirm: a task assigned to a guest counts as **assigned**. Only accounts get notifications and "My tasks". Since D17
  the host sets a guest's work status (see below).
- `PUT /meetings/{id}/project`: host only (`403`); also allowed after confirm. The project must be one the caller is a
  member of (`404` otherwise or if unknown) and not archived (`422`, `details.field = "project_id"`). Because the project
  owner can see and resolve flags of the meeting's tasks, the caller must **own the project or the project owner must be a
  participant of the meeting**; otherwise `403 forbidden`, message `"the project owner must take part in the meeting"`,
  `details: {field: "project_id"}`. Sending the current `project_id` again is a no-op `200` (even if that project is now
  archived); `null` detaches. Participants are **not** added to the project automatically.

## Several assignees per task (D17)
A task has **0-30 assignees** (participant accounts and/or guests of the meeting). Flags are per person. (The
per-person work status and progress note of v0.3 were removed in v0.3.1, see below.) The AI output is unchanged (`tasks.schema.json` 2.0.0: 0 or 1 assignee per
task); P02 holds: no assignee = empty list.

- Task gains `assignees: [{speaker_id, display_name, user_id, guest_id}]`, in display
  order (`[]` = nobody). Both ids `null` = an AI name nobody resolved yet. `assignee` = the first entry (or the all-null
  object) so the task still has the schema shape.
- `PATCH /meetings/{id}/tasks/{task_id}` takes `assignees: [{user_id} | {guest_id}, ...]`, which **replaces** the list
  (`[]` clears it). `422 invalid_request` (`details.field = "assignees"`) for: the same person twice, more than 30
  people, an item with both or neither id, a user who is not a participant, a guest of another meeting. The old
  `assignee` still works as a 1-item list (`null` or `{}` clears); sending both `assignee` and `assignees` -> `422`.
- `POST /meetings/{id}/tasks` takes `assignees` (same shape and rules); not together with `assignee_user_id` /
  `assignee_guest_id` (`422`).
- `?assignee_speaker_id=` on `GET /meetings/{id}/tasks` matches any assignee row with that speaker. Naming a speaker
  renames every assignee row with that `speaker_id`; a row that would become a person the task already has is dropped.
- Confirm: `details.unassigned_task_ids` lists kept tasks with no assignee **or** with an unresolved row. On confirm
  every account assignee gets `tasks_assigned`.
- My tasks (`GET /me/tasks`, MyTask): one item per (task, me). `flag` is the **caller's own** open flag; `flags: Flag[]`
  lists every open flag of the task (other people's flags without `note` and `suggested`: those are for the host).
  Every assignee may flag the task once: `409` only when I already have an open flag; withdraw removes only my flag.
- Flags resolve (`/flags`): items show the task from the flagger's point of view. Since v0.4 (D20) the host fixes the
  task in Trello and only answers the flag here (see "v0.4" below); the keep / edit / reassign / remove actions are
  gone.
- Projects: in the overview a task's `flag` = its oldest open flag. `stats.flagged` = tasks with at least one open
  flag; `by_member` = `{total, flagged}`: the member's tasks and whether they have an open flag on them.

## v0.3.1: in-app task management removed (D20)
Tasks are tracked outside the app (Notion export, D20 plan 2). Removed: `PATCH /me/tasks/{meeting_id}/{task_id}`,
`PATCH /meetings/{id}/tasks/{task_id}/assignees/guest/{guest_id}`, the `?status=` filter of `GET /me/tasks`, the
`WorkStatus` and `TaskColumn` schemas, `work_status` / `progress_note` on Task and TaskAssignee, `column` on MyTask,
`counts` on `GET /me/tasks` (now `flagged` = how many of my flags are open), `progress`, `done` and `open` in project
`stats`, `done` in `by_member`. No new `task_done` notifications are sent; old ones stay readable. The database columns
from migration 0005 stay but are no longer used (no migration).

## v0.4: tasks go to Trello (D20 plan 2)
Setup, board rules and states: [`trello-setup.md`](trello-setup.md). Planned meetings (plan 1) are the other part of
0.4.0, below.
- **Confirm** answers at once; the approved tasks are then sent **once, one way** to the meeting's project board in
  Trello (one private board per project, columns Cần làm / Đang làm / Xong, a card per task in "Cần làm") in the
  background. `Meeting.export_state`: `null` (never queued) | `pending` | `done` | `partial` | `failed` | `fake`
  (nothing sent, label it, D07) | `skipped` (the meeting is in no project, or the host may not export on this server).
  `Meeting.export_error` = why the whole export failed or was skipped (Trello unreachable, wrong key, no project); only
  the host sees it (null for others).
- **Task** gains `trello_url` (null when not exported, and for cards of the fake client), `exported_at` (set once the
  task is in Trello, also by the fake client) and `export_error` (why this task failed; host only, and the project owner
  on `/flags`).
- **User** gains `trello_username` (null = not linked). `PATCH /me {"trello_username": "name"}` links it (a leading `@`
  is fine): checked with Trello, `422` when no account has it, `409` when it is linked to another account or the
  server's export is off, `502 trello_unavailable` when Trello cannot be asked. `""` or `null` unlinks. Linked project
  members are put on (and taken off) their project boards in the background; card members are the linked assignees on
  the board, every assignee is also named in the card text. Someone who links (or joins the project) after the export
  is also added to their cards already in Trello, once; nothing else on a card changes.
- `POST /meetings/{id}/export/trello/retry` (host): `202` + Meeting (`pending`). Only for `partial` / `failed`, `fake`
  once the server has real keys, or `skipped` once the meeting is in a project and its host may export; else `409`
  with the reason (also when the server's export is off). Cards that exist are never created twice.
- **Read-only after confirm**: `PATCH /meetings/{id}/tasks/{task_id}` on a task in Trello -> `409` "the task is in
  Trello: change it there"; `POST /meetings/{id}/tasks` -> `409` (add missed work in Trello). **Segment text stays
  editable** after confirm (host only); the quote rule still applies, so the quotes in Trello stay true, and Trello is
  not changed.
- **Flags**: `POST /me/tasks/{m}/{t}/flag` only on a task in Trello (`409` "the task is not in Trello yet"); reasons,
  `note`, `suggested_user_id` and withdraw unchanged. `POST /flags/{id}/resolve` takes only `{reply?}` (`<= 500`);
  `action` and the other old fields -> `422`. Resolution `resolved`; the flagger gets `flag_resolved
  {task_title, by, reply}`. The app never changes the task. No new `task_reassigned` / `task_edited` notifications.
  Old flags keep `kept` / `edited` / `reassigned` / `removed` as history.
- `GET /me/tasks?flag=open`: only my flagged tasks. Projects: `stats.exported` and `by_member[].exported` = tasks in
  Trello.
- Deleting a meeting does not delete its Trello cards.
- `PUT /meetings/{id}/project` -> `409` once real cards of the meeting are on its project's board (they would be
  split over two boards).

## v0.4: planned meetings (D21)
Schedule meetings ahead of time, optionally create a Google Meet link via Meet REST API (`accessType: OPEN`), queue
SMTP invitations, updates, cancellations, and 1-hour reminders for all attendees (including the organizer), send
in-app bell notifications, and link the uploaded recording to the plan.

| Method | Path | Does |
|---|---|---|
| POST | `/meeting-plans` | Create a planned meeting (`201`); caller = organizer (always included in attendees). Auto-creates a Meet link when `meet_url` is omitted and Google Meet is configured (`meet_state`: `manual` when pasted, `created` when auto-created, `failed` + `meet_error` on Meet error, `none` when Meet is off) |
| GET | `/meeting-plans?from=&to=&project_id=&include_cancelled=` | List plans where caller is organizer, attendee, or member of the plan's project (sorted by `starts_at`). Defaults to `status = planned` (`include_cancelled=true` includes cancelled) and `starts_at >= now` in `Asia/Ho_Chi_Minh` (`from`/`to` are `YYYY-MM-DD` inclusive on `starts_at`; an explicit `from` includes past plans from that day) |
| GET | `/meeting-plans/{plan_id}` | Get one planned meeting (same visibility; strangers `404`), including `meet_state`, `meet_error`, and `meeting_id` |
| PATCH | `/meeting-plans/{plan_id}` | Update title, agenda, project, time, attendees, or `meet_url` (organizer only, `403` otherwise; `409` if cancelled or already started). Updates `meet_state` (`manual`, or `none` when cleared) and clears `meet_error` only when `meet_url` actually changes |
| POST | `/meeting-plans/{plan_id}/cancel` | Cancel the plan (organizer only; `409` if already cancelled or started) |
| POST | `/meeting-plans/{plan_id}/meet-link` | Create a Google Meet link when `meet_url` is null (organizer only; `409` if link exists, cancelled, or started; `503 meet_failed` if Meet fails — saving `meet_state = failed` and `meet_error` — or if Meet is not configured) |

- Validation: `starts_at` / `ends_at` are local `Asia/Ho_Chi_Minh` `YYYY-MM-DDTHH:MM`, `starts_at > now`, `ends_at > starts_at`, max 8 hours; `attendee_ids` de-duplicated 1-50 users (`PRIVATE_DIRECTORY` hidden users act as unknown); `meet_url` allows only `https://meet.google.com/...` (`""` = `null`).
- E-mail rules (no-op when `SMTP_HOST` is empty; every plan e-mail expires at `starts_at` UTC; tracked by `kind` in `email_outbox` and sent rows purged after 30 days):
  - Create: queues `invite` (`"Lời mời họp: {title}"`) + `reminder` (`"Sắp họp lúc HH:MM: {title}"`) at `starts_at - 60 min` (skipped if that moment has already passed).
  - `PATCH`: no-op or changing only `project_id` sends nothing and leaves the queue untouched. Otherwise drops unsent rows for the plan (except `removed` notices), sends `invite` to newly added attendees (and staying attendees whose invitation was still unsent, even if a prior invitation exhausted attempts), `removed` (`"Bạn không còn trong lịch họp: {title}"`, using the old title/time, no Meet link) to removed attendees whose invitation had already been sent, `changed` (`"Lịch họp thay đổi: {title}"`) to other staying attendees when content changed (or an earlier `changed` e-mail was still unsent), and re-schedules the 1-hour `reminder`.
  - `/meet-link`: same e-mail transition as a `meet_url` change.
  - `/cancel`: drops unsent rows and sends `cancelled` (`"Đã huỷ lịch họp: {title}"`, no Meet row or button) to all attendees.
- Bell notifications (also when mail is off, organizer never notified, `href = /plans/{plan_id}`):
  - `meeting_planned {title, starts_at, by}`: attendees at creation, and newly added attendees on `PATCH`.
  - `meeting_plan_changed {title, starts_at, by}`: kept attendees when title, agenda, time, or Meet link changed (including after `/meet-link` success); not sent for project-only or attendees-only changes.
  - `meeting_plan_cancelled {title, by}`: attendees on cancel.
  - `meeting_mail_failed {title, to, mail_kind, reason}`: the organizer only, when an e-mail of the plan is given up (5 failed tries, or its time passed before it could be sent, e.g. SMTP down); `to` = the attendee's display name, `mail_kind` = invite / changed / removed / cancelled / reminder, `reason` = short and secret-free.
- Linking a recording (`plan_id` on `POST /meetings`):
  - Unknown or hidden plan -> `422` (`details.field = "plan_id"`). Project member who is neither organizer nor attendee -> `403`. Cancelled, not started yet, or already linked -> `409`.
  - Defaults `title`, `participants` (plan's attendees, never hidden), and `project` (only if caller is a member, not archived, and project owner takes part; otherwise omitted without failing) for fields the client did not send; client values always win.
  - Linked atomically inside the insert transaction; deleting the meeting frees the plan (`ON DELETE SET NULL`).
- Out of scope (D21): Google Calendar events.

## Profile pictures
| Method | Path | Notes |
|---|---|---|
| PUT | `/me/avatar` | Multipart `file`: PNG, JPEG or WebP, at most 2 MB (type read from the bytes; never SVG). Returns `User` |
| DELETE | `/me/avatar` | Back to initials. Returns `User` |
| GET | `/avatars/{name}` | Any signed-in user. The name is random and changes with every picture, so it is cached for a year |

`User`, `UserBrief`, `PersonRef` (flags) and `TaskAssignee` carry `avatar_url` (null = show initials; null for guests).
The UI crops the picture to a 256 px square before upload, which also drops the photo's metadata (EXIF).

## Upload
`POST /meetings`, `multipart/form-data`: `file` (required; wav, mp3, m4a, webm; max 200 MB), `title`, `meeting_date`, `language` (default `vi-VN`),
`participant_ids`, `project_id`, `plan_id` (optional planned meeting to link; see v0.4 above), `guest_names` (repeated, optional; see D16 above).
Presigned URLs are not used (everything is local). Errors: `415 unsupported_media_type`, `413 file_too_large`, `422 invalid_request`, `403 forbidden`, `409 conflict`.

## Status
`status` is one of `queued → diarizing → transcribing → summarizing → done`, or `failed` (at any step). The AI pipeline diarizes **before** it transcribes (see `docs/ai-pipeline.md`).
`summarizing` covers LLM summary + task extraction. `progress` is 0-100 overall (100 only when `done`); `stage_progress` is 0-100 inside the stage or `null`.
When `failed`, `error` holds an error body (`asr_failed`, `diarization_failed`, `llm_failed`, ...). Poll every 2-3 s.
Transcript is available from `summarizing`; summary and tasks only when `done`; before that: `409 not_ready`.

## Tasks
Task fields are those of the schema (`task_id`, `title`, `assignee{speaker_id,display_name}`, `deadline`, `deadline_text`, `evidence[{segment_id,quote}]`, `confidence`)
plus **PROPOSED** `status` (`draft | approved | rejected`, new tasks start as `draft`) and `updated_at`, and since D17
`assignees[]` (`assignee` = the first of them).
`PATCH` accepts any of `title`, `assignees` (or the old `assignee`), `deadline`, `deadline_text`, `status`; `evidence`/`confidence` are read-only.
Deadline = local `YYYY-MM-DDTHH:MM` (23:59 when only the day was said, D10); unknown deadline = `null` (keep `deadline_text`); unknown assignee = `{speaker_id: null, display_name: null}` until P02 is decided. The list is not paginated; filter with `?status=` and `?assignee_speaker_id=`.

## Speaker naming
`PUT /meetings/{id}/speakers/{speaker_id}` body `{"display_name": "N.Nhật"}` (`null` clears). The server updates `speakers[]` in the transcript and
`assignee.display_name` of all tasks with that `speaker_id` (since D17: every assignee row with that `speaker_id`); `speaker_id` never changes. v0.2 also takes `{user_id}`, and
D16 `{guest_id}` (see Guests above). Use `N.Nhật` / `M.Nhật`, never just "Nhật".

## Pagination
List endpoints use `?limit=` (1-100, default 20) and `?offset=` (default 0). Response: `{ "items": [...], "total": 42, "limit": 20, "offset": 0 }`.

## Errors
Every non-2xx response: `{ "error": { "code": "...", "message": "human readable", "details": {} } }`.
Codes: `invalid_request` (400/422), `unsupported_media_type` (415), `file_too_large` (413), `audio_too_long` (413), `not_found` (404), `not_ready` (409),
`signup_closed` (403), `rate_limited` / `quota_exceeded` (429), `server_storage_full` (507),
`processing_failed`/`asr_failed`/`diarization_failed`/`llm_failed` (inside a failed status; `llm_failed` is also the 502 of `/ask`), `internal_error` (500),
`not_implemented` (501, endpoint in the contract but its feature is not merged yet).

## Example responses (mock data for the frontend)
Based on `data/samples/meetingone_demo_001.*`.

`POST /meetings` → `202`
```json
{ "meeting_id": "meetingone_demo_001", "title": "Họp tuần 1", "meeting_date": "2026-10-24", "status": "queued", "progress": 0,
  "created_at": "2026-10-24T09:00:00+07:00", "updated_at": "2026-10-24T09:00:00+07:00" }
```
`GET /meetings?limit=20&offset=0` → `200`
```json
{ "items": [ { "meeting_id": "meetingone_demo_001", "title": "Họp tuần 1", "meeting_date": "2026-10-24", "status": "done", "progress": 100,
    "audio": { "file_name": "meetingone_demo_001.wav", "duration_ms": 108000, "language": "vi-VN" },
    "created_at": "2026-10-24T09:00:00+07:00", "updated_at": "2026-10-24T09:03:10+07:00" } ],
  "total": 1, "limit": 20, "offset": 0 }
```
`GET /meetings/{id}/status` → `200` (in progress) and failed variant
```json
{ "meeting_id": "meetingone_demo_001", "status": "diarizing", "progress": 55, "stage_progress": 40, "error": null, "updated_at": "2026-10-24T09:01:30+07:00" }
```
```json
{ "meeting_id": "meetingone_demo_001", "status": "failed", "progress": 30, "stage_progress": null,
  "error": { "code": "asr_failed", "message": "Speech API returned an error", "details": {} }, "updated_at": "2026-10-24T09:01:00+07:00" }
```
`GET /meetings/{id}/transcript` → `200`
```json
{ "format_version": "1.0.0", "meeting_id": "meetingone_demo_001", "meeting_date": "2026-10-24", "timezone": "Asia/Ho_Chi_Minh",
  "audio": { "file_name": "meetingone_demo_001.wav", "duration_ms": 108000, "language": "vi-VN" },
  "speakers": [ { "speaker_id": "spk_01", "display_name": "Truyền" }, { "speaker_id": "spk_02", "display_name": null } ],
  "segments": [
    { "segment_id": "seg_0001", "speaker_id": "spk_01", "start_ms": 0, "end_ms": 11400,
      "text": "Hôm nay mình chốt hướng làm MeetingOne: đầu vào là file ghi âm, đầu ra gồm transcript, biên bản họp và danh sách công việc." },
    { "segment_id": "seg_0002", "speaker_id": "spk_02", "start_ms": 11800, "end_ms": 23200,
      "text": "Phần speech-to-text mình đang so sánh hai API. Mình sẽ kiểm thử trên ba file tiếng Việt và gửi bảng kết quả trước ngày 26/10." } ] }
```
`GET /meetings/{id}/summary` → `200`
```json
{ "meeting_id": "meetingone_demo_001", "summary": "Cuộc họp chốt hướng làm MeetingOne ... (biên bản, text)" }
```
`GET /meetings/{id}/tasks` → `200`
```json
{ "format_version": "2.0.0", "meeting_id": "meetingone_demo_001", "timezone": "Asia/Ho_Chi_Minh", "source": "transcript",
  "tasks": [ { "task_id": "task_0001",
    "title": "So sánh hai API speech-to-text trên ba file tiếng Việt, báo cáo lỗi diarization và thời gian xử lý",
    "assignee": { "speaker_id": "spk_02", "display_name": "N.Nhật", "user_id": null, "guest_id": null },
    "assignees": [ { "speaker_id": "spk_02", "display_name": "N.Nhật", "user_id": null, "guest_id": null } ],
    "deadline": "2026-10-26T23:59", "deadline_text": "trước ngày 26/10",
    "evidence": [ { "segment_id": "seg_0002", "quote": "Mình sẽ kiểm thử trên ba file tiếng Việt và gửi bảng kết quả trước ngày 26/10." } ],
    "confidence": 0.97, "status": "draft", "updated_at": "2026-10-24T09:03:10+07:00" } ] }
```
`PATCH /meetings/{id}/tasks/task_0001` body `{ "deadline": "2026-10-27T17:00", "status": "approved" }` → `200` with the full updated task (same shape as above).

`PUT /meetings/{id}/speakers/spk_02` body `{ "display_name": "N.Nhật" }` → `200` `{ "speaker_id": "spk_02", "display_name": "N.Nhật" }`

Error → `409`
```json
{ "error": { "code": "not_ready", "message": "Tasks are available when status is done", "details": { "status": "diarizing" } } }
```

## Open questions / gaps in the schemas
1. **No summary schema.** Summary is only an optional string in the tasks JSON (decisions P04); `/summary` is a PROPOSED wrapper. Plain string or structured (decisions, attendees)?
2. **No task review `status`** in `tasks.schema.json`, although the rule is "all tasks start as Draft". Proposed `status` + `updated_at` (schema allows extra properties, so it does not conflict).
3. **Unknown assignee** encoding is open (P02). Schema permits `speaker_id: null` / `display_name: null`; this contract assumes that until decided.
4. **No meeting/status/pagination/error schemas** exist; all are PROPOSED in `openapi.yaml`.
5. **No team-member entity.** Speaker naming takes a free `display_name`; do we need `GET /members` / `member_id` for a picker?
6. `transcript.schema.json` has no processing metadata (ASR provider, confidence per segment); `language` is a free string (`vi-VN` assumed). Edited transcript text (PATCH segments) is not specified; rule 4 forbids changing `segment_id`.
7. Schemas are JSON Schema draft-07, OpenAPI 3.1 uses 2020-12; fine for the used keywords but validators may warn.
8. Brief says Vy builds the frontend; `CLAUDE.md` lists Hân (frontend), Diệu (UI/UX), Vy (QA/data). Confirm who consumes the mock data.
9. Upload limit: `CLAUDE.md` says 200 MB and wav/mp3/m4a/webm; the old LLM test output mentions 25 MB and WAV/MP3 only. This contract follows `CLAUDE.md`.
10. The task said `schemas/`; the folder is actually `docs/schemas/`, so `$ref`s are relative to `docs/`.
