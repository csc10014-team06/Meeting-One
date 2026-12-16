# D20 plan 3 — UI/UX for the meeting-first app

Decision: `docs/decisions.md` D20 (planned meetings changed by D21: e-mails from the app, no Google Calendar). Status: in progress (part done, see below), updated 11/12. One owner (design +
frontend). Depends on the contracts of plans 1 and 2.

## Goal
The app should read as a **meeting** tool: plan the meeting, hold it on Google Meet, upload the recording, review the
transcript, minutes and tasks, send the tasks to Notion. Order of work:
1. **The D20 screens** (below) — the main job of this plan.
2. **A short polish pass** — the instructor asked for a better UI overall. **Lower priority: do it last**, only when
   the D20 screens work end to end; drop it if time runs out.

Design first in Figma, then build from the approved frames.

## Already done (no need to redo)
| What | Where | PR |
|---|---|---|
| In-app task management removed: board, deadline calendar, work status (To do / In progress / Done), progress notes, guest status editor, project progress bars, their CSS and strings | backend, frontend, contract 0.3.1 | #17 |
| "Việc của tôi" is a read-only list (task, meeting, evidence, project, deadline, flag; flag + withdraw) | `MyTasksPage` (`/tasks`) | #17 |
| New Home layout: cards "Cuộc họp chờ xác nhận" (host) and "Cuộc họp đang xử lý"; "Dự án gần đây" on the left (newest meeting first; the arrow opens the project's meetings in place, the name opens the project page; a group for meetings in no project); a month calendar of meetings on the right with "Sắp tới" | `HomePage`, `MeetingCalendar`, `monthGrid` | #18 |

What is left for this plan is in **bold** in the screen list.

## Navigation (sidebar)
| Now | After D20 |
|---|---|
| "Cuộc họp mới" button | **Two actions: "Lên lịch họp" (plan) and "Tải bản ghi lên" (upload)** |
| Trang chủ | Trang chủ (done; plan 1 adds planned meetings to its calendar) |
| Dự án | Dự án |
| Công việc (read-only list) | **"Việc của tôi" with Notion links** |
| Cờ cần xử lý (hosts) | **"Cần xử lý" (hosts/owners) — flags to fix in Notion** |
| — | **"Lịch họp" — upcoming and past planned meetings** |

Routes: add `/plans`, `/plans/new`, `/plans/:id`, `/plans/:id/edit`. `/tasks` keeps its path; `/my-tasks` still
redirects to `/tasks`.

## Screens
### Changed
1. **Home** (`HomePage`): layout done. **Left: add the planned meetings of plan 1** to the calendar and to "Sắp tới":
   pass them as `CalMeeting` items (`date`, `title`, `to` = plan page, `sub` = time · project); show the time and a
   Meet link in "Sắp tới". No other change.
2. **Meeting page** (`MeetingPage`, tasks tab): **each approved task shows a "Mở trong Notion" link once exported.**
   **Header: export state** — Đang chuyển / Đã chuyển N việc / K việc lỗi + Retry (host only) / "Xuất thử" label in
   fake mode. **If the meeting came from a plan:** Meet link, planned time and attendees in the header. Assignees,
   deadline (+ "nói là: …"), evidence: unchanged.
3. **Review page** (`ReviewPage`): **confirm button text "Xác nhận và chuyển sang Notion"; the confirm dialog says tasks
   become read-only in MeetingOne afterwards.** Editing before confirm is unchanged (D13).
4. **Upload** (`NewMeetingPage`): **optional "Bản ghi của cuộc họp đã lên lịch" picker** (my plans that started and
   have no recording); choosing one pre-fills title, project and participants.
5. **Việc của tôi** (`MyTasksPage`): read-only list done. **Add per row: "Mở trong Notion"; group by project/meeting;
   filter "Có báo vấn đề"; empty state says tasks live in Notion.** Flag form and withdraw: unchanged.
6. **Cần xử lý** (`FlagsPage`): **per flag: task, flagger, reason, note, suggested person, evidence; actions "Mở trong
   Notion" (primary) and "Đã xử lý trong Notion" (reply box, then resolve). Remove the keep/edit/reassign/remove
   buttons.**
7. **Project page** (`ProjectPage`): progress bars already gone. **Add: meeting timeline (planned + held), tasks per
   member (total / in Notion / open flags), "Lên lịch họp cho dự án" button.**
8. **Delete meeting dialog**: **one line "Các việc đã chuyển sang Notion vẫn giữ trong Notion".**

### New (needs plan 1)
9. **Lên lịch họp** form: title, project, date, start/end time, attendees (people picker; project members
   pre-selected), agenda, optional Meet link (empty = the app creates one). Note under the form: "MeetingOne sẽ gửi
   e-mail mời kèm link Meet cho người tham dự, và nhắc lại 1 tiếng trước giờ họp" (D21).
10. **Plan page**: time, Meet link (copy + open), attendees, agenda, Meet state (created / pasted / failed + Retry /
    none + "Tạo link Meet"), cancelled label, organizer actions Edit / Cancel (confirm dialog says who will get an
    e-mail), and after the start time "Tải bản ghi lên" (goes to upload with the plan pre-selected); once linked,
    "Xem biên bản". No Google Calendar link (D21).
11. **Lịch họp** list: tabs Sắp tới / Đã qua; each row links to the plan page.

## Polish pass (instructor: "improve the UI") — lower priority, do last
Start only when screens 1-11 work end to end; drop it if time runs out.
1. List the issues on the current screens in one Figma page "D20 audit"; the team picks which to fix.
2. Check at least: spacing and typography match the v3 tokens; loading / empty / error states on every list; long
   Vietnamese names and titles do not break layouts; button labels say the result ("Chuyển sang Notion", not "OK");
   one primary action per screen.
3. Known small items: the project-page task table and "Việc của tôi" on a 375 px phone; the stacked home calendar on
   tablets (≤ 1080 px) is wide.

## Rules (from the team's decisions)
- Every string in both `strings.vi.ts` and `strings.en.ts` (D14). Vietnamese is the demo language.
- `confidence` only shown ("Độ tin cậy thấp" below 0.6), never drives a button (rule 2).
- Unknown deadline shows "Chưa rõ hạn" plus the original words; never an invented date (rule 6).
- Fake Notion results are labelled on screen (D07).
- Text from the transcript, Notion URLs and user input are rendered as text, never raw HTML; external links open with
  `rel="noopener noreferrer"` and only for `https://meet.google.com/` and
  `https://www.notion.so/` (or the configured Notion domain).
- Accessible: keyboard reachable, labelled form fields, focus returns after dialogs (`frontend-a11y` skill).
- Works at 1280 px desktop and 375 px mobile.

## Frontend work
- API: `npm run gen:api` after the 0.4.0 contract; hooks in `src/api/plans.ts` (new) and `src/api/tasks.ts` /
  `work.ts` (changed: Notion fields, new resolve body, export state + retry).
- Mock mode: MSW handlers for every new/changed endpoint so the screens work with `VITE_MOCK=1` before the backend.
- Tests (vitest): plan form validation (end after start, at least one attendee), plan page states (Meet created / pasted /
  failed / none, cancelled), planned meetings on the home calendar, my-tasks Notion link, flags page resolve with reply,
  meeting export states, upload with plan.
- `npm run typecheck`, `npm test`, `npm run build` must pass.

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
This plan is one person's job: design and frontend. Start from `main` after #17 and #18 are merged.
1. Figma frames for screens 2-11 (desktop + mobile); Home only needs the planned-meeting entries. The team reviews.
2. Review the contract changes of plans 1 and 2 before their owners start coding.
3. Navigation, Lịch họp, plan form/page, upload picker, planned meetings on Home, against `VITE_MOCK`.
4. Meeting tasks tab, review confirm, Việc của tôi, Cần xử lý, project page and delete dialog, against `VITE_MOCK`.
5. Switch to the real backend when plans 1 and 2 are merged into `d20`; check both languages on desktop + mobile.
6. **Lower priority, last:** the polish pass above.

Output: frontend PR(s) into `d20` with screenshots, `npm run typecheck`, `npm test`, `npm run build` passing.

## Done when
Screens 1-11 match the approved frames on desktop and mobile in both languages, the flow "plan -> upload -> review ->
confirm -> Notion -> flag -> resolve" works end to end on localhost, and screenshots are attached to the PRs. The
polish pass is not required.
