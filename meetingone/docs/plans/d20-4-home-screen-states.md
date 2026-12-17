# Home screen ("Trang chủ"): components per screen state

Status: **draft for the UI redesign** (Long, 14/12). Companion to `d20-3-ui-meeting-first.md`.
Mockup with the collapsible pinned projects: https://claude.ai/artifact/HCSppCJVbWv65vyKmjXcUm (private until shared).

The home page answers three questions, in this order:
1. **What is next?** (the next meeting, and joining it)
2. **What is waiting for me?** (name speakers, review tasks, upload a recording, flags)
3. **Where are my projects?** (pinned projects, collapsed by default)

Everything else (all meetings, all tasks, the full calendar) is one click away and is **not** repeated here.

## 1. Components

| # | Component | What it shows | Data (API v0.4) |
|---|---|---|---|
| C1 | Sidebar | Logo, Trang chủ, Dự án, Lịch họp, Việc của tôi (Trello ↗), Cần xử lý (count badge), pinned project shortcuts, user card | `/me`, counts from C5 |
| C2 | Greeting header | Date and time, "Chào buổi sáng/chiều/tối, {display_name}.", one summary line ("Còn N cuộc họp và M việc chờ bạn.") | `/me`, C4 + C5 counts |
| C3 | Primary actions | **Lên lịch họp** (filled), **Tải bản ghi lên** (secondary) | — |
| C4 | Next-meeting card | Project chip, title, time, Meet / attendees / my role, countdown, **Vào Google Meet ↗**, Chương trình họp | `/meeting-plans` (status `planned`, earliest `ends_at >= now`) |
| C5 | Waiting-for-you card | Up to 3 rows, each a verb + object + arrow ("Duyệt 6 việc · Tuần 3"); "Xem tất cả (N)" when more | meetings with `review_state` `naming_speakers` / `in_review` that I host, ended plans without a recording, open flags |
| C6 | Ask bar | "Hỏi bất cứ điều gì về cuộc họp và dự án…", project scope picker, send | D19 Ask / search |
| C7 | Pinned projects (accordion) | One row per pinned project; a row opens to its details (see §3) | `/projects`, `/projects/{id}/overview` |
| C8 | Meetings outside projects | "N cuộc họp không thuộc dự án · Xem →" | `/meetings` without project |
| C9 | Toasts | Short result messages (meeting planned, recording uploaded) | — |

## 2. Screen states of the whole page

| State | When | C2 header | C4 next meeting | C5 waiting | C7 pinned | Notes |
|---|---|---|---|---|---|---|
| **S0 Loading** | first fetch | skeleton lines | skeleton card (same size, no countdown) | 3 skeleton rows | 3 skeleton rows (collapsed height) | Keep the layout fixed: no jump when data arrives |
| **S1 First use** | no project, no meeting, no plan | "Chào {name}. Bắt đầu với cuộc họp đầu tiên." | hidden | hidden | **empty state**: "Chưa có dự án nào" + **Tạo dự án** + **Lên lịch họp** | C3 stays; C6 hidden (nothing to ask about) |
| **S2 Normal** | a meeting later today or later | "Còn N cuộc họp và M việc chờ bạn." | card with countdown "25 phút / đến giờ họp" (or date if not today) | rows | accordion, only the project of the next meeting open | The default design |
| **S3 Meeting soon** (≤ 15 min) | start within 15 min | same | card highlighted, **Vào Google Meet** is the main button | same | same | Countdown turns to minutes |
| **S4 Meeting in progress** | `starts_at <= now < ends_at` | "Bạn đang có cuộc họp." | label "Đang diễn ra", **Vào Google Meet** | same | same | Do not hide an in-progress meeting (the API list must filter on `ends_at`) |
| **S5 Meeting ended, no recording** | plan ended, no `meeting_id` linked | same | next meeting (if any) | top row: **Tải bản ghi · {title}** | project row badge "Cần bản ghi" | Upload links the recording to the plan |
| **S6 No upcoming meeting** | no planned meeting ahead | "Không có cuộc họp sắp tới." | replaced by a small card: "Chưa có lịch họp" + **Lên lịch họp** | rows | rows show "Chưa có lịch" instead of the date chip | |
| **S7 Nothing waiting** | C5 has 0 rows | "Không còn việc nào chờ bạn." | as above | compact "Đã xong hết ✓" (no list) | badges hidden | Never show an empty card frame |
| **S8 Error** | an API call fails | — | per card: "Không tải được. Thử lại" + button | same per card | same | One failing card must not blank the page |
| **S9 Mobile** (< 768 px) | narrow screen | 2 lines max | full width, Meet button full width | below C4 | full width; row shows name + badge + chevron (date on a 2nd line) | Sidebar becomes a top bar / drawer; C6 below C4 |

## 3. Pinned projects (C7): the dropdown

Showing every project fully (3 columns of cards) is too much. Each project is **one row**; details open on demand.

### Row anatomy (collapsed)
`[avatar] Name · role · N người · N cuộc họp  —  [date chip] next meeting title  —  [one badge]  [chevron]`

- **Date chip:** "14:00" (today, dark), "T7 12" (another day, tinted), "Chưa có lịch" (none).
- **One badge only**, the most urgent for me, in this order:
  1. "Cần gán tên" (a meeting I host is at checkpoint 1)
  2. "Cần bạn duyệt" (a meeting I host is at checkpoint 2)
  3. "Cần bản ghi" (a plan of this project ended without a recording)
  4. "Xuất lỗi" (host only: an export of this project is `failed` / `partial`)
  5. "{n} cờ" (open flags for me to resolve)
  6. none
  When there are several, show the top one + "+2" (the count of the others).
- The whole row is a `<button aria-expanded>`; the chevron rotates. Keyboard: Tab to the row, Enter/Space toggles.

### Row states

| State | Shows |
|---|---|
| **R1 Collapsed** | row anatomy only (72–80 px high) |
| **R2 Expanded** | below the row: **Gần đây** (2 latest meetings with their status pill), **+ Lên lịch** and **Tải bản ghi** (both pre-filled with this project), link "Tất cả N cuộc họp →" |
| **R3 Expanded, no meetings yet** | "Dự án chưa có cuộc họp" + **+ Lên lịch** |
| **R4 Loading details** | the row opens at once with 2 skeleton lines (details come from `/projects/{id}/overview`) |
| **R5 Details failed** | "Không tải được chi tiết. Thử lại" inside the opened area |
| **R6 Archived / left project** | not listed here (remove from pins automatically) |

### Status pills inside "Gần đây"

| Meeting state (API) | Pill |
|---|---|
| `status` queued … summarizing | "Đang xử lý" (grey, spinner) |
| `status = failed` | "Lỗi xử lý" (red) |
| `review_state = naming_speakers` | "Cần gán tên" (amber) |
| `review_state = in_review` | "Cần bạn duyệt" for the host, "Chờ host duyệt" for others |
| confirmed, `export_state = done` | "✓ Đã xuất Trello" |
| confirmed, `export_state = fake` | "Xuất thử" (must be labelled, D07) |
| confirmed, `export_state = partial / failed` | host: "Xuất lỗi"; others: "✓ Đã xác nhận" |
| confirmed, `export_state = skipped` | "Không thuộc dự án" / host: reason |
| confirmed, `export_state = pending` | "Đang xuất…" |

### Open / closed rules
- Default: **only the project of the next meeting is open**; the others are closed. With no upcoming meeting, all are closed.
- "Mở tất cả / Thu gọn tất cả" link next to the "Dự án ghim" title.
- Remember the open/closed choice per user in `localStorage` (UI only, not shared).
- More than 5 pinned projects: show 5 + "Xem thêm N dự án" (opens the Dự án page, not a longer list here).
- "Sửa danh sách ghim" opens a picker (checkbox list of my projects, max 5, drag to reorder).

## 4. Next-meeting card (C4) by plan state

| Plan state | Card |
|---|---|
| `meet_state = created` or `manual` | **Vào Google Meet ↗** (opens `meet_url` in a new tab) |
| `meet_state = none` | "Link Meet sẽ được gửi sau"; organizer also sees **Dán link Meet** |
| `meet_state = failed` | attendees: "Chưa có link Meet"; organizer: "Không tạo được link Meet" + **Thử lại** (`/meet-link`) |
| `status = cancelled` | not shown on home (it is shown in the bell: `meeting_plan_cancelled`) |
| I am the organizer | "Bạn chủ trì" + small **Sửa** link |
| An e-mail of this plan failed (bell `meeting_mail_failed`, organizer only) | small warning line "1 lời mời chưa gửi được" linking to the plan |

## 5. Rules the design must keep (from the team rules)
- AI output is always a **Draft** until a person confirms it; badges never say a task is done or approved by AI.
- `confidence` is never shown as a reason to skip review.
- An unknown assignee shows "Chưa xác định người phụ trách", never a guessed name.
- Exported tasks are read-only here: the home page links to Trello, it never edits a task.
- Every interactive element is a real `<button>` or `<a>`, ≥ 44 px touch target, text contrast ≥ 4.5:1;
  badge colours also differ in lightness (do not rely on red/green only).

## 6. Missing in the backend (needs a ticket before the UI can ship)
- **Pins:** there is no pin endpoint yet (`GET/PUT /me/pinned-projects`, max 5, ordered). Until then: pin = the projects I own or attended most recently (client side).
- **Upcoming list:** `GET /meeting-plans` filters on `starts_at >= now`, so S4 (in progress) disappears; filter on `ends_at`.
- **Waiting-for-you counts:** one endpoint (or an `overview` field) for "my pending actions" to avoid N calls per project.
- **Contract:** the bell kind `meeting_mail_failed` must be added to `docs/openapi.yaml` (`NotificationKind`) and `docs/api-contract.md`.
