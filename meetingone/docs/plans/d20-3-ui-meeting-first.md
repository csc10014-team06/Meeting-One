# D20 plan 3 — UI/UX for the meeting-first app

Decision: `docs/decisions.md` D20. Status: plan, not started. Depends on the contracts of plans 1 and 2.

## Goal
The app should read as a **meeting** tool: plan the meeting, hold it on Google Meet, upload the recording, review
the transcript, minutes and tasks, send the tasks to Notion. The instructor also asked for a better UI overall, so
this plan covers both the screens D20 changes and a short polish pass. Diệu designs first in Figma; Hân builds from
the approved frames.

## Navigation (sidebar)
| Today (v3) | After D20 |
|---|---|
| New meeting (button) | Two actions: "Lên lịch họp" (plan) and "Tải bản ghi lên" (upload) |
| Home | Home (meeting-first, see below) |
| Projects | Projects |
| Tasks (board) | "Việc của tôi" — read-only list with Notion links and flags |
| Flags (hosts) | "Cần xử lý" (hosts/owners) — flags to fix in Notion |
| — | "Lịch họp" — upcoming and past planned meetings |
Routes: add `/plans`, `/plans/new`, `/plans/:id`, `/plans/:id/edit`; `/tasks` keeps its path but becomes the
read-only list (`TaskManagerPage` replaced by `MyTasksPage`); `/my-tasks` still redirects to `/tasks`.

## Screens
### Changed
1. **Home** (`HomePage`): top: "Sắp diễn ra" (next 3 plans with time, Meet link, attendees); middle: meetings
   waiting for me (name speakers / review / processing); bottom: recent meetings with summary preview.
   No task counters by work status.
2. **Meeting page** (`MeetingPage`, tasks tab): each approved task shows assignees, deadline (+ "nói là: …"
   deadline text), evidence (unchanged), and a "Mở trong Notion" link once exported. Meeting header shows export
   state: Đang chuyển / Đã chuyển N việc / K việc lỗi + Retry (host only) / "Xuất thử" label in fake mode.
   If the meeting came from a plan: Meet link, planned time and attendees in the header area.
3. **Review page** (`ReviewPage`): confirm button text "Xác nhận và chuyển sang Notion"; the confirm dialog says
   tasks become read-only in MeetingOne afterwards. Editing before confirm is unchanged (D13).
4. **Upload** (`NewMeetingPage`): optional "Bản ghi của cuộc họp đã lên lịch" picker (my plans that started and
   have no recording); choosing one pre-fills title, project and participants.
5. **Việc của tôi** (new `MyTasksPage`, replaces `TaskManagerPage` board): list grouped by project/meeting; each row:
   title, deadline, meeting, "Mở trong Notion", flag state; "Báo vấn đề" opens the existing flag form (reason, note,
   suggested person); "Rút lại" withdraws. Filter: project, "Có báo vấn đề". Empty state explains tasks live in Notion.
6. **Cần xử lý** (`FlagsPage`): per flag: task, flagger, reason, note, suggested person, evidence; actions:
   "Mở trong Notion" (primary) and "Đã xử lý trong Notion" (opens a reply box, then resolves). The old
   keep/edit/reassign/remove buttons are removed.
7. **Project page** (`ProjectPage`): meeting timeline (planned + held), latest summaries, tasks per member
   (total / in Notion / open flags), "Lên lịch họp cho dự án" button. No To do/In progress/Done progress bar.
8. **Delete meeting dialog**: one line "Các việc đã chuyển sang Notion vẫn giữ trong Notion".

### New (plan 1)
9. **Lên lịch họp** form: title, project, date, start/end time, attendees (people picker; project members
   pre-selected), agenda. Note under the form: "Google Calendar sẽ gửi lời mời qua e-mail cho người tham dự".
10. **Plan page**: time, Meet link (copy + open), Google Calendar link, attendees, agenda, calendar state
    (created / fake label / failed + Retry), organizer actions Edit / Cancel (confirm dialog), and after the start
    time "Tải bản ghi lên" (goes to upload with the plan pre-selected); once linked, "Xem biên bản".
11. **Lịch họp** list: tabs Sắp tới / Đã qua; each row links to the plan page.

## Polish pass (instructor: "improve the UI")
Diệu lists the issues on the current screens first (one Figma page "D20 audit"), then fixes the ones the team agrees on.
Check at least: consistent spacing/typography with the v3 tokens, loading/empty/error states on every list,
long Vietnamese names and titles not breaking layouts, button labels that say the result ("Chuyển sang Notion",
not "OK"), and one primary action per screen.

## Rules (from the team's decisions)
- Every string in both `strings.vi.ts` and `strings.en.ts` (D14). Vietnamese is the demo language.
- `confidence` only shown ("Độ tin cậy thấp" below 0.6), never drives a button (rule 2).
- Unknown deadline shows "Chưa rõ hạn" plus the original words; never an invented date (rule 6).
- Fake calendar/Notion results are labelled on screen (D07).
- Text from the transcript, Notion URLs and user input are rendered as text, never raw HTML; external links open with
  `rel="noopener noreferrer"` and only for `https://meet.google.com/`, `https://calendar.google.com/` and
  `https://www.notion.so/` (or the configured Notion domain).
- Accessible: keyboard reachable, labelled form fields, focus returns after dialogs (`frontend-a11y` skill).
- Works at 1280 px desktop and 375 px mobile.

## Frontend work
- API: `npm run gen:api` after the 0.4.0 contract; hooks in `src/api/plans.ts` (new) and `src/api/tasks.ts` /
  `work.ts` (changed: no work status, new resolve body, export state + retry).
- Mock mode: MSW handlers for every new/changed endpoint so the screens work with `VITE_MOCK=1` before the backend.
- Remove: board columns, work-status controls (`AssigneeStatus.tsx` status part), progress notes, the guest status
  editor, `TaskManagerPage` and its test; keep `DeadlineCalendar` only if the new design uses it.
- Tests (vitest): plan form validation (end after start, at least one attendee), plan page states (created / failed /
  fake / cancelled), my-tasks flag + withdraw, flags page resolve with reply, meeting export states, upload with plan.
- `npm run typecheck`, `npm test`, `npm run build` must pass.

## Work split (suggested; Long assigns)
| Part | Who | Output |
|---|---|---|
| 3A D20 audit + Figma frames for screens 1-11 (desktop + mobile) | Diệu | Figma page "D20", reviewed by Long + Hân |
| 3B Navigation, Home, Lịch họp, plan form/page, upload picker | Hân | frontend PR 1 (needs plan 1 contract) |
| 3C Meeting tasks tab, review confirm, Việc của tôi, Cần xử lý, project page, delete dialog | Hân (+ Long if time is short) | frontend PR 2 (needs plan 2 contract) |
| 3D Vietnamese/English copy review, UI test checklist on desktop + mobile | Vy | checklist entries |
Order: 3A audit + frames -> review -> 3B and 3C against `VITE_MOCK` -> switch to the real backend -> 3D.

## Done when
All 11 screens match the approved frames on desktop and mobile, both languages, the flows "plan -> upload -> review
-> confirm -> Notion -> flag -> resolve" work end to end on localhost, and screenshots are attached to the PRs.
