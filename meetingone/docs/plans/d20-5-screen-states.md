# All screens: components per screen state

Status: **draft for the UI redesign** (Long, 14/12). The home page has its own file: `d20-4-home-screen-states.md`.
Screen list and routes come from `d20-3-ui-meeting-first.md`; the export target is **Trello** (D22, proposed), so
read "Trello" wherever plan 3 says "Notion".

How to read this file: each screen lists its **components** (Cx), then a table of **states**. For each state the table
says which components are shown, hidden or changed. If a component is not named in a row, it looks as in the normal
state. "Primary" = the one filled black button of that state (one per state).

## 0. Shared patterns (every screen)

| Pattern | Rule |
|---|---|
| Shell | Sidebar (desktop) / top bar + drawer (< 768 px), bell with unread count, user card |
| Loading | Skeletons with the final size; never a blank page or a centred spinner for a whole page |
| Empty | Short sentence + the one action that fills it ("Chưa có cuộc họp. **Lên lịch họp**") |
| Error | Inside the failing block: what failed + **Thử lại**; the rest of the page keeps working |
| Not allowed (403) / gone (404) | Full-page message "Bạn không có quyền xem trang này" / "Không tìm thấy" + **Về trang chủ** |
| Saving | Button shows a spinner and is disabled; text stays ("Đang lưu…") |
| Read-only | Grey lock icon + one line why ("Đã chuyển sang Trello: sửa trong Trello") |
| Fake mode (D07) | Yellow label "Xuất thử" / "AI giả lập" wherever a result is not real |
| Mobile | One column; tables become cards; sticky bottom bar for the primary action |

Status pills (same everywhere): Đang xử lý (grey) · Lỗi xử lý (red) · Cần gán tên / Cần bạn duyệt / Cần bản ghi (amber)
· Chờ host duyệt (grey) · Đã xác nhận (green outline) · Đã xuất Trello (green) · Xuất thử (yellow) · Xuất lỗi (red,
host only) · Đã huỷ (strikethrough grey).

---

## 1. Lịch họp (`/plans`)
**C1** tabs Sắp tới / Đã qua · **C2** "Lên lịch họp" button · **C3** filter by project · **C4** plan rows (date block,
title, time, project chip, my role, Meet button, status pill) · **C5** empty state.

| State | Components |
|---|---|
| Loading | C1, C2, C3 + 5 skeleton rows |
| Sắp tới, has plans | C4 rows sorted by start; a plan in progress is on top with "Đang diễn ra" and **Vào Google Meet** (primary) |
| Sắp tới, none | C5 "Chưa có cuộc họp sắp tới" + **Lên lịch họp** (primary) |
| Đã qua | C4 rows with pill: "Cần bản ghi" (+ **Tải bản ghi** for organizer/attendees) / "Đã có biên bản" (+ Xem biên bản) / "Đã huỷ" |
| Filtered, no match | "Không có cuộc họp trong dự án này" + Xoá bộ lọc |
| Mobile | rows become cards; Meet button full width |

## 2. Lên lịch họp / Sửa lịch (`/plans/new`, `/plans/:id/edit`)
**C1** title · **C2** project picker · **C3** date + start/end · **C4** attendees picker (project members pre-selected) ·
**C5** agenda · **C6** Meet link (optional; empty = app creates one) · **C7** e-mail note (D21) · **C8** Save / Cancel.

| State | Components |
|---|---|
| New, empty | all fields; C8 **Lên lịch** disabled until title, time and 1 attendee are set |
| Project chosen | C4 fills with its members (removable chips) |
| Invalid | inline error under the field: end before start, time in the past, no attendee |
| Saving | C8 spinner "Đang lên lịch…" |
| Saved | go to plan page + toast "Đã lên lịch. Lời mời sẽ được gửi qua e-mail." |
| Mail off on server | C7 says "Máy chủ chưa bật e-mail: người tham dự chỉ thấy thông báo trong app" |
| Meet off on server | C6 becomes required-looking hint "Dán link Meet (máy chủ không tự tạo link)" |
| Edit | same form filled; C7 lists who gets "đã thay đổi" / "đã bị xoá khỏi cuộc họp" e-mails before saving |
| Edit, plan cancelled or started | not reachable; plan page shows why |

## 3. Plan page (`/plans/:id`)
**C1** header (title, time, project, organizer, status pill) · **C2** Meet block · **C3** attendees list · **C4** agenda ·
**C5** organizer actions (Sửa, Huỷ lịch) · **C6** recording block · **C7** mail warning (organizer only).

| State | Components |
|---|---|
| Before start, Meet `created` / `manual` | C2 link + **Vào Google Meet** + Copy; C5 for organizer |
| Meet `none` | C2 "Link Meet sẽ được gửi sau"; organizer: **Tạo link Meet** + "Dán link" |
| Meet `failed` | C2 attendees: "Chưa có link Meet"; organizer: "Không tạo được link" + **Thử lại** |
| In progress | C1 pill "Đang diễn ra"; **Vào Google Meet** primary |
| Ended, no recording | C6 **Tải bản ghi lên** (primary, upload with this plan pre-selected); C5 hidden |
| Ended, recording linked | C6 meeting status pill + **Xem biên bản** |
| Cancelled | C1 "Đã huỷ" + who/when; C2, C5, C6 hidden |
| Organizer, e-mail failed (`meeting_mail_failed`) | C7 "Chưa gửi được lời mời cho Vy" + reason |
| Cancel dialog | lists the attendees who will get the cancel e-mail; **Huỷ lịch** (red) / Giữ lại |

## 4. Tải bản ghi lên (`/meetings/new`)
**C1** drop zone (wav, mp3, m4a, webm, ≤ 200 MB) · **C2** "Bản ghi của cuộc họp đã lên lịch" picker · **C3** title ·
**C4** project · **C5** participants · **C6** Upload.

| State | Components |
|---|---|
| Empty | C1, C2 (only if I have ended plans without recording), C3–C5, C6 disabled |
| Plan chosen | C3–C5 pre-filled from the plan (editable) |
| File chosen | file name, size, duration; C6 **Tải lên** enabled |
| Wrong type / too big | C1 red: "Chỉ nhận wav, mp3, m4a, webm, tối đa 200 MB" |
| Quota reached (D18) | banner "Hết lượt hôm nay" ; C6 disabled |
| Uploading | progress bar with %, **Huỷ**; fields locked |
| Uploaded | go to Processing page |

## 5. Đang xử lý (`/meetings/:id/processing`)
**C1** steps (Tách người nói → Chép lời → Tóm tắt & tìm việc) · **C2** progress bar · **C3** message · **C4** actions.

| State | Components |
|---|---|
| `queued` | C1 all grey, C3 "Đang chờ đến lượt" |
| `diarizing` / `transcribing` / `summarizing` | current step active, C2 %, C3 "Bạn có thể rời trang, sẽ có thông báo khi xong" |
| `awaiting_speakers` | go to Speakers page (host) / "Chờ host gán tên" (others) |
| `failed` | C1 failed step red, C3 error in plain words, C4 host: **Thử lại** + Xoá cuộc họp |
| `done` | go to Review (host) or Meeting page (others) |

## 6. Gán tên người nói, checkpoint 1 (`/meetings/:id/speakers`)
**C1** speaker list (label, sample audio, suggested name + how: giọng mẫu / chưa rõ) · **C2** name picker (members,
guests, "Khách mới") · **C3** short transcript preview per speaker · **C4** **Xác nhận người nói**.

| State | Components |
|---|---|
| Normal | C1 rows; voice-matched names pre-filled with "từ giọng mẫu" tag |
| Unknown speaker | row shows "Chưa xác định người nói" (never a guessed name, rule 6); C4 still allowed |
| Two speakers mapped to one person | inline warning "2 nhãn cùng là Vy: đúng không?" |
| Not host | read-only list + "Chờ host gán tên" |
| Saving / done | C4 spinner → go to Processing (summary runs) |

## 7. Duyệt việc, checkpoint 2 (`/meetings/:id/review`)
**C1** summary (biên bản) editor · **C2** task list (title, assignees, deadline + "nói là: …", evidence quote with
play-from-segment, confidence hint) · **C3** per-task actions (Duyệt, Sửa, Bỏ) · **C4** transcript side panel ·
**C5** **Xác nhận và chuyển sang Trello** · **C6** confirm dialog.

| State | Components |
|---|---|
| All Draft | every task pill "Nháp"; C5 disabled until each task is approved or rejected (or "Duyệt tất cả nháp" checkbox in C6) |
| Task without assignee | "Chưa xác định người phụ trách" in amber; picker opens in place |
| Deadline unknown | "Chưa rõ hạn" + original words |
| Low confidence (< 0.6) | small "Độ tin cậy thấp" text only; no other effect (rule 2) |
| Evidence clicked | C4 scrolls to the segment and plays from `start_ms` |
| Confirm dialog (C6) | counts (N duyệt, M bỏ), project/board name, "Sau khi xác nhận, việc chỉ sửa được trong Trello" |
| No project | C6 warns "Cuộc họp chưa thuộc dự án: việc sẽ không được chuyển sang Trello" + Chọn dự án |
| Not host | read-only; banner "Chờ host duyệt" |
| Confirmed | go to Meeting page, tab Việc |

## 8. Trang cuộc họp (`/meetings/:id`)
**C1** header (title, date, project, people, from-plan block with Meet/time) · **C2** export banner (host) · **C3**
tabs Biên bản / Bản ghi & lời thoại / Việc · **C4** audio player · **C5** Ask the meeting panel · **C6** menu (In,
Xuất file, Xoá).

| State | Components |
|---|---|
| Processing / needs action | C1 status pill + link to the right step; C3 tabs show what exists |
| Confirmed, export `pending` | C2 "Đang chuyển sang Trello…" |
| Export `done` | C2 "Đã chuyển N việc sang Trello" + **Mở bảng Trello**; each task row "Mở trong Trello" |
| Export `partial` / `failed` | C2 red (host only): "K việc lỗi" + reason + **Thử lại**; others see "Đã xác nhận" |
| Export `fake` | C2 yellow "Xuất thử: chưa gửi sang Trello" |
| Export `skipped` | C2 reason + **Chọn dự án** (no project) |
| Task with refused card member | task row shows the error line (host only) |
| Tab Việc, member | read-only rows + **Báo vấn đề** on my own exported tasks |
| Delete dialog | "Các thẻ đã chuyển sang Trello vẫn còn trong Trello" |

## 9. Dự án (`/projects`, `/projects/:id`)
List: **C1** project cards/rows (name, role, members, next meeting, pending badge) · **C2** Tạo dự án.
Project page: **C3** header + members · **C4** timeline (planned + held meetings) · **C5** tasks per member (total /
in Trello / open flags) · **C6** **Lên lịch họp cho dự án** · **C7** Trello board link.

| State | Components |
|---|---|
| List, none | "Chưa có dự án" + **Tạo dự án** |
| Project, no meetings | C4 empty + C6 primary |
| Owner | member add/remove, rename, archive; C7 |
| Member | read-only members; C7 only if my Trello is linked, else "Liên kết Trello trong Hồ sơ để vào bảng" |
| No Trello board yet | C7 "Bảng Trello sẽ được tạo khi cuộc họp đầu tiên được xác nhận" |
| Archived | banner "Đã lưu trữ"; C6 hidden |

## 10. Việc của tôi (`/tasks`)
**C1** group by project/meeting · **C2** task row (title, meeting, deadline, evidence quote, Trello link, flag state) ·
**C3** filter "Có báo vấn đề" · **C4** flag form.

| State | Components |
|---|---|
| None | "Chưa có việc nào được giao cho bạn. Việc được quản lý trong Trello sau khi host xác nhận." |
| Normal | C1 + C2 rows, **Mở trong Trello** per row |
| Trello not linked | banner "Liên kết Trello để được thêm vào thẻ" → Hồ sơ |
| Flag open | row pill "Đã báo vấn đề" + Rút lại |
| Flag resolved | pill "Host đã xử lý" + host reply |
| Flag form (C4) | reason list, note, suggested person; **Gửi** |

## 11. Cần xử lý (`/flags`, hosts and project owners)
**C1** flag cards (task, who flagged, reason, note, suggested person, evidence) · **C2** **Mở trong Trello** (primary) ·
**C3** "Đã xử lý trong Trello" with reply box.

| State | Components |
|---|---|
| None | "Không có vấn đề nào cần xử lý ✓" |
| Open flags | C1 newest first, C2, C3 |
| Resolving | reply box open, **Đánh dấu đã xử lý** |
| Resolved | moves to "Đã xử lý" section (collapsed) |

## 12. Tìm kiếm & Hỏi cuộc họp (`/search`, Ask panel)
**C1** search box + project scope · **C2** results (meeting, segment quote, time; click = play) · **C3** Ask answer
with citations.

| State | Components |
|---|---|
| Empty query | recent searches + hint |
| Results | C2 grouped by meeting, matched words highlighted (as text, never raw HTML) |
| No results | "Không tìm thấy" + tip (bỏ dấu không cần thiết) |
| Ask answering | spinner "Đang đọc lời thoại…" |
| Ask answer | text + citation chips (each opens the segment) |
| Ask no valid citation | "Không tìm thấy trong cuộc họp này" (never a guess, D19) |

## 13. Hồ sơ (`/profile`, `/profile/voice`)
**C1** name, nicknames, e-mail · **C2** password · **C3** voice sample (consent, record, play, delete) · **C4** Trello
account link.

| State | Components |
|---|---|
| No voice sample | C3 consent text + **Ghi âm giọng mẫu** |
| Recording | timer, level meter, **Dừng**; mic denied: how to allow it |
| Voice saved | play + Ghi lại + Xoá |
| Trello not linked | C4 username field + **Liên kết** |
| Trello linking | spinner on **Liên kết** while the app checks the username with Trello; unknown username → "Không có tài khoản Trello tên này" |
| Trello linked | "@username" + Bỏ liên kết; 409 → "Tài khoản Trello này đã liên kết với người khác" |
| Trello off on server | C4 hidden |

## 14. Chuông thông báo (panel)
**C1** list (icon per kind, text, time, unread dot) · **C2** Đánh dấu đã đọc.

| Kind | Text / link |
|---|---|
| `speakers_waiting` / `review_waiting` | "Cuộc họp X cần bạn gán tên / duyệt" → step page |
| `tasks_assigned` | "Bạn có N việc mới từ X" → Việc của tôi |
| `flag_sent` / `flag_resolved` | → Cần xử lý / Việc của tôi |
| `meeting_planned` / `meeting_plan_changed` / `meeting_plan_cancelled` | → plan page |
| `meeting_mail_failed` (organizer) | "Chưa gửi được e-mail cho {to}: {reason}" → plan page (red icon) |
| Empty | "Không có thông báo mới" |

## 15. Đăng nhập (`/login`, `/signup/voice`)
Login: e-mail, password, **Đăng nhập**; wrong password → inline error; locked or rate-limited (D18) → "Thử lại sau N
phút". Sign-up closed on the shared server → no sign-up link. After first login with a one-time password → force
"Đổi mật khẩu", then the voice-sample step (skippable).

---

## Rules every state must keep
- AI output is a Draft until the host confirms; nothing is approved, assigned or sent because of `confidence`.
- Unknown person or deadline is shown as unknown, never guessed.
- Exported tasks are read-only here; edits happen in Trello.
- Transcript text, names and links are rendered as text; external links only to `meet.google.com` and `trello.com`,
  `rel="noopener noreferrer"`.
- Every string in `strings.vi.ts` and `strings.en.ts` (D14); 44 px touch targets; contrast ≥ 4.5:1; works at 1280 and
  375 px.
