# D20 plan 1 — Planned meetings (Google Calendar event + Meet link)

Decision: `docs/decisions.md` D20 (1). Status: plan, not started. One owner (Google setup + backend); the plan 3 owner reviews the contract changes.

## Goal
A member plans a meeting in MeetingOne. The app creates a Google Calendar event with a Google Meet link and the
attendees. Google sends the invitation e-mails. After the meeting, the recording is uploaded and linked to the plan,
so the plan, the recording, the minutes and the tasks stay together.

## What the user sees (acceptance criteria)
1. "Lên lịch họp" form: title, project (optional), date, start time, end time, attendees, agenda (optional).
   Choosing a project pre-selects its members as attendees; anyone can be removed or added (team accounts only).
2. On save: the plan is stored, and a Calendar event is created with a Meet link. The plan page shows the Meet link,
   the Google Calendar link, the attendees and the time.
3. Each attendee receives Google's invitation e-mail (with the Meet link) and gets a bell notification in the app.
4. The organizer can edit the time/attendees (the event is updated, Google e-mails the change) or cancel the plan
   (the event is cancelled, Google e-mails the attendees).
5. An "Upcoming meetings" list (Home page and project page) shows plans that have not happened yet.
6. After the start time, the plan shows "Tải bản ghi lên". Uploading from there links the new meeting to the plan and
   pre-fills title, project and participants.
7. If Google cannot be reached, the plan is still saved with "Chưa tạo được lịch Google" and a Retry button. Nothing
   is lost and nothing is retried silently in a loop.

## Reminders: what Google does and does not do
- `sendUpdates=all` makes Google e-mail every attendee the invitation (and later updates/cancellation).
- The event's `reminders` setting only applies to the **organizer's** calendar. Attendees get reminders from their own
  Google Calendar defaults (normally a pop-up 10 minutes before; an e-mail only if they turned that on).
- So we promise "invitation e-mail + the attendee's own Calendar reminder", not "an e-mail X minutes before".
  An app-sent reminder e-mail would need a new decision (D20 keeps "the app sends no e-mail").

## Design
### Google account and auth
- One **team Google account** is the organizer of every event (simplest; no per-user Google sign-in).
  A service account cannot invite attendees or create Meet links on a free Gmail account, so use OAuth with a refresh
  token for that team account.
- Scope: `https://www.googleapis.com/auth/calendar.events` only.
- One-time helper `python -m backend.admin google-auth` (installed-app OAuth flow on the host machine) prints nothing
  secret to the terminal and writes `GOOGLE_REFRESH_TOKEN` into `.env`.
- `.env` keys (add names to `.env.example`, values never committed): `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
  `GOOGLE_REFRESH_TOKEN`, `GOOGLE_CALENDAR_ID` (default `primary`), `CALENDAR_MODE=auto|fake|real`
  (same idea as `PIPELINE`: auto = real when the three Google keys are set, else fake).
- Risk: while the Google OAuth app is in "Testing" status, refresh tokens expire after **7 days**. Either publish the
  app (unverified warning is fine for 7 users) or re-run `google-auth` before every demo. Put this in `docs/demo-runbook.md`.

### Data model (migration `0008_meeting_plans`, see "Working in parallel")
```
meeting_plans
  plan_id            INTEGER PK
  title              TEXT NOT NULL
  agenda             TEXT NULL            (<= 2000 chars)
  project_id         INTEGER NULL FK projects ON DELETE SET NULL
  organizer_user_id  INTEGER NULL FK users ON DELETE SET NULL
  starts_at          TEXT NOT NULL        local 'YYYY-MM-DDTHH:MM' (same style as D10 deadlines)
  ends_at            TEXT NOT NULL        > starts_at, same day or later
  timezone           TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh'
  status             TEXT NOT NULL        planned | cancelled
  calendar_state     TEXT NOT NULL        pending | created | failed | fake
  calendar_error     TEXT NULL            short message, never a token
  google_event_id    TEXT NULL
  meet_url           TEXT NULL
  calendar_url       TEXT NULL            event htmlLink
  meeting_id         TEXT NULL FK meetings ON DELETE SET NULL   (the uploaded recording)
  created_at, updated_at
meeting_plan_attendees
  plan_id  FK meeting_plans ON DELETE CASCADE, user_id FK users ON DELETE CASCADE, PK (plan_id, user_id)
```
A plan is separate from `meetings` on purpose: every `meetings` row has audio and a pipeline status, a plan has none.
Guests (D16) have no e-mail, so they cannot be invited; they are still added to the uploaded meeting as today.

### Backend
- `backend/services/calendar.py`: `CalendarClient` protocol with `create_event`, `update_event`, `cancel_event`;
  `GoogleCalendarClient` (httpx, token refresh, timeout 15 s, raises `CalendarError` with a short message) and
  `FakeCalendarClient` (returns `https://meet.google.com/fake-xxxx`, `calendar_state = fake`, label shown in the UI as
  "Lịch thử (không gửi lời mời)" — D07: fake results must be labelled).
- Create call: `POST calendars/{id}/events?conferenceDataVersion=1&sendUpdates=all` with `summary`, `description`
  (agenda + link back to the plan page), `start/end {dateTime, timeZone}`, `attendees [{email}]`,
  `conferenceData.createRequest {requestId: uuid4, conferenceSolutionKey: {type: "hangoutsMeet"}}`.
  Read `hangoutLink` and `htmlLink` from the response.
- Update: `PATCH .../events/{eventId}?sendUpdates=all`. Cancel: `DELETE .../events/{eventId}?sendUpdates=all`.
- The Google call runs inside the request (one call, ~1 s). On `CalendarError` the plan is saved with
  `calendar_state = failed`; the API answers 201 with that state (not 500). No background retry loop.
- New router `backend/api/plans.py`:
  | Method | Path | Who | Notes |
  |---|---|---|---|
  | POST | `/meeting-plans` | any signed-in user (becomes organizer) | 1-50 attendees, all existing users; organizer is added automatically; if `project_id` is set the user must be a member |
  | GET | `/meeting-plans?from=&to=&project_id=` | organizer, attendees, project members | default: upcoming, sorted by `starts_at` |
  | GET | `/meeting-plans/{id}` | same | includes attendees and linked `meeting_id` |
  | PATCH | `/meeting-plans/{id}` | organizer | title, agenda, times, attendees; updates the event |
  | POST | `/meeting-plans/{id}/cancel` | organizer | sets `cancelled`, cancels the event |
  | POST | `/meeting-plans/{id}/calendar/retry` | organizer | only when `calendar_state = failed` |
- `POST /meetings` (upload) accepts an optional `plan_id` form field: allowed for the organizer or an attendee, plan
  not cancelled and not already linked. It pre-fills title/project and adds the plan attendees as participants.
- Bell notifications (in-app, `services/notify.py`): `meeting_planned {title, starts_at, by}`,
  `meeting_plan_changed {title, starts_at, by}`, `meeting_plan_cancelled {title, by}` to attendees (skip the organizer).
- Validation: times are local `YYYY-MM-DDTHH:MM`, `ends_at > starts_at`, duration <= 8 h, title 1-200 chars, attendee
  ids unique. Errors use the existing error helpers (`invalid`, `conflict`, `not_found`).
- Never log tokens or the full Google response; log the plan id and the HTTP status only.

### Contract
- `docs/openapi.yaml` 0.3.1 -> 0.4.0 (shared with plan 2): `MeetingPlan`, `MeetingPlanIn`, the endpoints above,
  `plan_id` on the upload form, the new notification kinds. Then `npm run gen:api` in `frontend/`.
- `docs/api-contract.md`: one section "Planned meetings". Both files need a reviewer (contract between teammates).

## Tests (offline, no Google key)
- `backend/tests/test_plans.py` with `FakeCalendarClient` and a `FailingCalendarClient`:
  create/list/get/edit/cancel, permissions (non-attendee 404, non-organizer edit 403), validation (end before start,
  unknown user, project not a member), calendar failure -> 201 with `failed`, retry -> `created`,
  upload with `plan_id` links and pre-fills, a second upload with the same plan -> 409, cancelled plan -> 409.
- `GoogleCalendarClient` unit test with a mocked httpx transport: request body has `conferenceDataVersion=1`,
  `sendUpdates=all`, `hangoutsMeet`, attendee e-mails; a 401 becomes `CalendarError` without the token in the message.
- `test_migrations.py`: 0008 up/down.
- Manual (real account, once): create a plan with 2 teammates, check both got the invitation e-mail with the
  Meet link, edit the time, cancel. Record the result in `docs/test-checklist.md`.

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
This plan is one person's job: Google setup, backend and tests. The screens are in plan 3.
1. Write the contract changes (`openapi.yaml`, `api-contract.md`); the plan 3 owner reviews them before coding.
2. Google Cloud project, OAuth client, team Google account, `google-auth` helper, note in `docs/demo-runbook.md`.
3. `services/calendar.py` (Google + fake clients) with the mocked-httpx tests.
4. Migration, models, `plans.py` router, upload `plan_id`, notifications, with `test_plans.py`.
5. Manual check with real invitations; add the result to `docs/test-checklist.md`.
Output: one backend PR into `d20`, `python -m pytest -q` passing.

## Out of scope
App-sent e-mails, per-user Google sign-in, recurring meetings, reading attendees' availability, joining or recording
the Meet call (D08), syncing changes made directly in Google Calendar back to the app.
