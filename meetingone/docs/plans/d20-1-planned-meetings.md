# D20 plan 1 — Planned meetings (Google Meet link + e-mails from the app)

Decision: `docs/decisions.md` D20 (1), changed by **D21** (no Google Calendar; the app sends its own e-mails).
Status: in progress, updated 13/12. Backend part 1 is in PR #20 (`dieu/planned-meetings`); the rest is listed under
"Still to do". One owner (Google + SMTP setup + backend); the plan 3 owner reviews the contract changes.

## Goal
A member plans a meeting in MeetingOne. The app creates a Google Meet link and e-mails every attendee an invitation,
later changes, a cancellation, and a reminder 60 minutes before the start. After the meeting, the recording is
uploaded and linked to the plan, so the plan, the recording, the minutes and the tasks stay together.

## What the user sees (acceptance criteria)
1. "Lên lịch họp" form: title, project (optional), date, start time, end time, attendees, agenda (optional), Meet link
   (optional; empty = the app creates one). Choosing a project pre-selects its members as attendees; anyone can be
   removed or added (team accounts only).
2. On save: the plan is stored with a Meet link. The plan page shows the Meet link, the attendees, the agenda and the time.
3. Each attendee (organizer included) gets an invitation e-mail with the Meet link, and a bell notification in the app
   (organizer excluded from the bell).
4. The organizer can edit title/agenda/time/attendees/Meet link before the start: kept attendees get a "changed"
   e-mail, new ones an invitation, removed ones a "no longer invited" e-mail. Cancelling e-mails everyone.
5. 60 minutes before the start every attendee gets a reminder e-mail (skipped when the plan is made less than 60
   minutes ahead). Unsent e-mails expire at the start time; a newer e-mail replaces an older unsent one.
6. An "Upcoming meetings" list (Home page and project page) shows plans that have not started and are not cancelled.
7. After the start time, the plan shows "Tải bản ghi lên". Uploading from there links the new meeting to the plan and
   pre-fills title, project and participants.
8. If Google Meet cannot be reached, the plan is still saved, the page shows "Chưa tạo được link Meet" with a Retry
   button (or the organizer pastes a link). If SMTP is down, e-mails wait in the outbox and are retried with back-off.
   Nothing is lost and the request never fails because of Google or SMTP.

## E-mails (D21)
| Kind | When | To | Meet link |
|---|---|---|---|
| `invite` | plan created; attendee added; Meet link created while their invitation is still unsent | new attendees | yes (or "sent later") |
| `changed` | title, agenda, time or Meet link changed | kept attendees | yes |
| `removed` | attendee removed | removed attendees (old title/time) | no |
| `cancelled` | plan cancelled | all attendees | no |
| `reminder` | `starts_at - 60 min` | all attendees | yes |
- Changing only the project sends nothing. A newer e-mail drops older unsent rows of the plan (except `removed`).
- Every plan e-mail expires at `starts_at`. Accounts on reserved domains (`.test`, `example.com`, ...) are never mailed.
- Bodies are plain text + HTML from one template; all user text is escaped; links only to `https://meet.google.com/`
  and `APP_URL`. The subject collapses whitespace (no header injection).

## Design
### Accounts and secrets
- **Meet:** one team Google account owns every Meet space. Meet REST API `POST https://meet.googleapis.com/v2/spaces`
  with `accessType: OPEN` (the owner is not in the call to admit people; D21 accepts that anyone with the link joins).
  OAuth refresh token for that account, scope `https://www.googleapis.com/auth/meetings.space.created` only.
- **Mail:** SMTP (Gmail with an App Password works). `SMTP_PORT=465` = TLS from the start; other ports need STARTTLS.
- `.env` keys (names in `.env.example`, values never committed): `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`,
  `SMTP_PASSWORD`, `MAIL_FROM`, `MAIL_FROM_NAME`, `APP_URL`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
  `GOOGLE_REFRESH_TOKEN`. Empty `SMTP_HOST` = mail off; any Google key empty = Meet off. Both are optional.
- Checks: `python -m backend.admin mail-test <email>` and `python -m backend.admin meet-test`.
- Risk: while the Google OAuth app is in "Testing" status, refresh tokens expire after **7 days**. Publish the app or
  renew the token before every demo; put this in `docs/demo-runbook.md`.
- Risk: e-mail bodies hold titles, agendas and names; the SMTP provider is an approved processor for them (D21/D06).

### Data model (migration `0008_meeting_plans`, see "Working in parallel")
```
meeting_plans
  plan_id            INTEGER PK
  title              TEXT NOT NULL
  agenda             TEXT NULL            (<= 2000 chars)
  project_id         INTEGER NULL FK projects ON DELETE SET NULL
  organizer_user_id  INTEGER NULL FK users ON DELETE SET NULL
  starts_at          TEXT NOT NULL        local 'YYYY-MM-DDTHH:MM', Asia/Ho_Chi_Minh (same style as D10 deadlines)
  ends_at            TEXT NOT NULL        > starts_at, at most 8 h later
  status             TEXT NOT NULL        planned | cancelled
  meet_url           TEXT NULL
  meet_state         TEXT NOT NULL        none | created | manual | failed       (TO DO)
  meet_error         TEXT NULL            short message, never a token            (TO DO)
  meeting_id         TEXT NULL FK meetings ON DELETE SET NULL (the uploaded recording) (TO DO)
  created_at, updated_at
meeting_plan_attendees
  plan_id  FK meeting_plans ON DELETE CASCADE, user_id FK users ON DELETE CASCADE, PK (plan_id, user_id)
email_outbox
  email_id PK, user_id FK users CASCADE, plan_id FK meeting_plans CASCADE NULL,
  kind TEXT NOT NULL (invite|changed|removed|cancelled|reminder|test)              (TO DO)
  subject, body_text, body_html, created_at, next_try_at, expires_at, attempts, sent_at, last_error
```
A plan is separate from `meetings` on purpose: every `meetings` row has audio and a pipeline status, a plan has none.
Guests (D16) have no e-mail, so they cannot be invited; they are still added to the uploaded meeting as today.
The migration is not merged yet, so the TO DO columns go into `0008` itself (no new migration).

### Backend
- `backend/services/meet.py`: `create_link(cfg)` (token refresh + create space, timeout 10 s, raises `MeetError`
  with a short message, never the token). Done.
- `backend/services/mail.py`: `render`, `enqueue` (adds an outbox row in the caller's transaction, no network), and
  the `Mailer` background thread (every 30 s, batch of 50, back-off `5 min * 2^attempts`, at most 5 attempts, pauses
  5 min when SMTP is unreachable). Done. To do: select and drop rows by `kind`, not by subject prefix; count a dropped
  connection as an attempt; delete sent rows older than 30 days.
- `backend/services/plan_mail.py`: the e-mail rules above. Done.
- Router `backend/api/plans.py`:
  | Method | Path | Who | Notes |
  |---|---|---|---|
  | POST | `/meeting-plans` | any signed-in user (becomes organizer) | 1-50 attendees, existing users; organizer added automatically; with `project_id` the user must be a member; creates the Meet link when none is given |
  | GET | `/meeting-plans?from=&to=&project_id=&include_cancelled=` | organizer, attendees, project members | default (TO DO): upcoming and not cancelled, sorted by `starts_at`; `from`/`to` = `YYYY-MM-DD` |
  | GET | `/meeting-plans/{id}` | same | includes attendees, `meet_state` and the linked `meeting_id` (TO DO) |
  | PATCH | `/meeting-plans/{id}` | organizer, before the start | title, agenda, project, times, attendees, Meet link |
  | POST | `/meeting-plans/{id}/cancel` | organizer, before the start | sets `cancelled`, e-mails everyone |
  | POST | `/meeting-plans/{id}/meet-link` | organizer | when there is no link; `503 meet_failed` on error |
- The Google call runs inside the request after the open write transaction is committed (no SQLite lock). A Meet
  error never fails the create: the plan is saved with `meet_state = failed` (TO DO: today it only logs).
- TO DO: `POST /meetings` (upload) accepts an optional `plan_id` form field: organizer or attendee only, plan not
  cancelled, started, and not already linked (409 otherwise). It pre-fills title/project and adds the attendees as
  participants.
- TO DO: bell notifications (`services/notify.py`): `meeting_planned {title, starts_at, by}`,
  `meeting_plan_changed {title, starts_at, by}`, `meeting_plan_cancelled {title, by}` to attendees (skip the organizer).
- Validation: times are local `YYYY-MM-DDTHH:MM`, start in the future, `ends_at > starts_at`, duration <= 8 h,
  title 1-200 chars, attendee ids de-duplicated, Meet link only `https://meet.google.com/...`.
- Never log tokens, passwords, recipients or e-mail bodies; log the plan/e-mail id and the HTTP/SMTP code only.
- One `Mailer` per process: run the server with one worker (current scripts do).

### Contract
- `docs/openapi.yaml` 0.3.1 -> 0.4.0 (shared with plan 2): `MeetingPlan`, `MeetingPlanCreate`, `MeetingPlanUpdate`,
  the endpoints above, `meet_failed`; TO DO: `meet_state`, `meeting_id`, `plan_id` on the upload form, the new
  notification kinds. Then `npm run gen:api` in `frontend/`.
- `docs/api-contract.md`: section "v0.4: planned meetings". Both files need a reviewer (contract between teammates).

## Tests (offline, no Google key, no SMTP server)
- `backend/tests/test_plans.py`: create/list/get/edit/cancel, permissions (stranger 404, non-organizer 403),
  validation, e-mail rules per change, Meet failure keeps the plan, no DB lock during the Meet call. Done.
  TO DO: `meet_state = failed` then retry -> `created`; default list hides past and cancelled plans; upload with
  `plan_id` links and pre-fills, second upload with the same plan -> 409, cancelled plan -> 409; bell notifications.
- `backend/tests/test_mail.py` (fake SMTP): render escaping, back-off, reserved domains, pause on connect error, no
  secrets in errors. Done. `backend/tests/test_meet.py` (mocked HTTP): token + space calls, errors without secrets. Done.
- `test_migrations.py`: 0008 up/down. Done.
- Manual (real accounts, once): plan with 2 teammates, both get the invitation with a working Meet link, edit the time
  (change e-mail), remove one (removed e-mail), cancel, and a reminder 60 minutes before. Record it in
  `docs/test-checklist.md`.

## Working in parallel
The three plans run at the same time, one owner each. Shared rules (same text in all three plans):
1. **Contract first, in one PR.** The plan 1 and plan 2 owners write both contract changes (`docs/openapi.yaml`
   0.4.0, `docs/api-contract.md`) in one PR; the plan 3 owner reviews it. Backend and frontend coding start when it is
   merged (aim: day 1). The Figma work of plan 3 does not wait for it.
2. **One integration branch `d20`.** Every plan merges into `d20`, not into the main branch. `d20` goes to the main
   branch only when all three plans are in and the flow "plan -> upload -> review -> confirm -> Notion -> flag ->
   resolve" works. Reason: plan 2 makes exported tasks read-only and changes the flag-resolve body the current flags
   page uses, so plan 2 without plan 3 breaks the app.
3. **Migrations:** plan 1 is `0008`, plan 2 is `0009`. Whoever merges second sets their `down_revision` to the other
   one's revision, so there is only one head (`test_migrations.py` checks it).
4. **Shared files** (`backend/services/notify.py`, `backend/settings.py`, `.env.example`, `docs/test-checklist.md`):
   only add lines; do not reorder or reformat them, so merges stay simple.
5. **Cross-plan piece:** "upcoming planned meetings" on the project overview needs plan 1's table. Plan 2 leaves it
   out; whoever merges into `d20` last adds it.

## Steps (one owner)
This plan is one person's job: Google + SMTP setup, backend and tests. The screens are in plan 3.
1. Contract changes (`openapi.yaml`, `api-contract.md`); the plan 3 owner reviews them. Done in PR #20, needs review.
2. Google Cloud project, Meet REST API, OAuth client, team account; SMTP account; note in `docs/demo-runbook.md`.
3. `services/meet.py`, `services/mail.py`, `services/plan_mail.py` with tests. Done.
4. Migration, models, `plans.py` router with `test_plans.py`. Done.
5. Still to do: `kind` column, `meet_state`, default upcoming list, upload `plan_id` + `meeting_id`, bell
   notifications, outbox clean-up, contract update.
6. Manual check with real e-mails; add the result to `docs/test-checklist.md`.
Output: backend PR into `d20`, `python -m pytest -q` passing.

## Out of scope
Per-user Google sign-in, Google Calendar events or `.ics` attachments, recurring meetings, reading attendees'
availability, joining or recording the Meet call (D08), e-mails other than the planned-meeting ones of D21, an
unsubscribe page.
