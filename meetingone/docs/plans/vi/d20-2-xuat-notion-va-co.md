# D20 kế hoạch 2 — Chuyển việc đã xác nhận sang Notion; gắn cờ sau khi chuyển

> Bản tiếng Việt của `docs/plans/d20-2-notion-export-and-flags.md`. Nếu hai bản khác nhau, **bản tiếng Anh là bản chính**.

Quyết định: `docs/decisions.md` D20 (2) và (3). Trạng thái: kế hoạch, chưa làm. Một người làm (cài đặt Notion + backend); người làm kế hoạch 3 xem lại phần contract.

## Mục tiêu
Sau khi chủ trì xác nhận cuộc họp, mọi việc đã duyệt được gửi **một lần, một chiều** sang database Notion của nhóm.
Từ đó Notion là nơi mọi người theo dõi công việc. Trong MeetingOne việc đó chỉ xem được (read-only) và có link tới
trang Notion. Nếu người được giao thấy việc trên Notion có vấn đề, họ gắn cờ trong MeetingOne; chủ trì sửa trên Notion
rồi đánh dấu cờ đã xử lý.

Vòng đời: `draft -> (chủ trì xem/sửa, D13) -> confirmed -> exported (chỉ xem, có thể gắn cờ)`.

## Người dùng thấy gì (tiêu chí nghiệm thu)
1. Chủ trì bấm xác nhận ở trang duyệt (luật như hiện nay: không còn bản nháp, mọi việc giữ lại đều có người phụ trách).
   Cuộc họp hiện "Đang chuyển sang Notion…" rồi "Đã chuyển N việc sang Notion".
2. Mỗi việc đã chuyển có link "Mở trong Notion". Không còn nút sửa cho việc đã chuyển.
3. Nếu Notion lỗi với một số việc, chủ trì thấy "K việc chưa chuyển được" kèm lý do và nút Thử lại. Thử lại chỉ gửi
   các việc chưa chuyển (không bao giờ tạo trùng).
4. Trong Notion, database của nhóm có một trang cho mỗi việc với người phụ trách, hạn chót (có giờ), câu nói gốc về hạn,
   các trích dẫn bằng chứng và link quay về cuộc họp trong MeetingOne.
5. "Việc của tôi" liệt kê các việc đã chuyển của tôi (chỉ xem, link Notion, cờ của tôi nếu có). Không còn
   Cần làm / Đang làm / Xong.
6. Với việc đã chuyển mà tôi được giao, tôi có thể "Báo vấn đề" (gắn cờ): lý do + ghi chú (không bắt buộc) + người
   đề xuất (không bắt buộc). Tôi có thể rút lại cờ đang mở của mình.
7. Chủ trì (hoặc chủ dự án) thấy các cờ đang mở ở trang "Cần xử lý", mở việc trên Notion, sửa ở đó, rồi bấm
   "Đã xử lý trong Notion" kèm trả lời (không bắt buộc). Người gắn cờ nhận thông báo chuông kèm câu trả lời.
8. Việc chưa chuyển sang Notion thì không gắn cờ được (trước khi xác nhận, chủ trì sửa trực tiếp như hiện nay).

## Cài đặt Notion (một lần)
- Tạo một internal integration trong workspace của nhóm; lấy token. Tạo database như bên dưới và chia sẻ nó cho
  integration (mục "Connections"). Workspace phải riêng tư cho nhóm (D06: trích dẫn là dữ liệu cá nhân).
- Các khóa trong `.env` (tên ghi trong `.env.example`, giá trị không bao giờ commit): `NOTION_TOKEN`,
  `NOTION_DATABASE_ID`, `NOTION_VERSION` (cố định một phiên bản API; xem tài liệu khi code — với `2025-09-03` parent
  là `data_source_id`, với `2022-06-28` là `database_id`), `NOTION_MODE=auto|fake|real`
  (auto = real khi có token + database id, ngược lại fake), `APP_BASE_URL` (cho link quay về; trên server chung là
  link tunnel, D18).

### Các thuộc tính của database
| Thuộc tính | Kiểu Notion | Giá trị |
|---|---|---|
| Name | title | tên việc (cắt ở 2000 ký tự) |
| Assignees | multi_select | tên hiển thị của mọi người phụ trách (tài khoản và khách, D16/D17) |
| Deadline | date | `deadline` có giờ và `time_zone` = múi giờ cuộc họp; để trống khi `null` (luật 6) |
| Deadline text | rich_text | `deadline_text` đúng như lời nói trong cuộc họp |
| Status | status | của Notion; app không đặt gì (mặc định "Not started") |
| Meeting | rich_text | tiêu đề + ngày cuộc họp |
| Project | select | tên dự án, trống nếu không có |
| Evidence | rich_text | các dòng `seg_0012: "trích dẫn"` (mỗi đoạn text <= 2000 ký tự) |
| Confidence | number | độ tin cậy của AI hoặc trống; chỉ để hiển thị (luật 2) |
| MeetingOne link | url | `{APP_BASE_URL}/meetings/{meeting_id}?tab=tasks&task={task_id}` |
| MeetingOne ID | rich_text | `{meeting_id}/{task_id}` — dùng để tìm trang đã có (tránh tạo trùng) |
Nội dung trang lặp lại mỗi bằng chứng dưới dạng khối trích dẫn (`seg_xxxx` + câu trích) để đọc được mà không cần mở app.

## Thiết kế
### Dữ liệu (migration `0009_notion_export`, xem "Làm song song")
- `tasks`: thêm `notion_page_id TEXT NULL`, `notion_url TEXT NULL`, `exported_at TEXT NULL`, `export_error TEXT NULL`.
- `meetings`: thêm `export_state TEXT NULL` — `null` (chưa xác nhận) | `pending` | `done` | `partial` | `failed` | `fake`.
- Các cột `task_assignees.work_status / progress_note` vẫn giữ trong bảng (không xóa cột SQLite cho đỡ rủi ro) nhưng
  không đọc/ghi nữa. Các kết quả xử lý cờ cũ (`kept`, `edited`, …) giữ làm lịch sử; kết quả mới dùng `resolved`.

### Job chuyển sang Notion
- `backend/services/notion.py`: protocol `NotionClient` (`find_page(external_id)`, `create_page(props, children)`);
  `HttpNotionClient` (httpx, `Authorization: Bearer`, `Notion-Version`, timeout 20 giây; gặp 429 thì chờ theo
  `Retry-After`, tối đa 3 lần; khoảng 3 request/giây) và `FakeNotionClient` (id giả, URL tới trang giữ chỗ, trạng thái
  `fake`, UI ghi rõ "Xuất thử (không gửi Notion)", D07).
- `backend/services/export_notion.py`: `export_meeting(s, meeting_id, client)`:
  với mỗi việc có `review_status = approved` và `notion_page_id IS NULL`:
  1. `find_page("{meeting_id}/{task_id}")` — nếu đã có trang (bị dừng sau khi tạo, trước khi lưu) thì dùng lại trang đó;
  2. nếu không thì `create_page(...)`; 3. lưu `notion_page_id`, `notion_url`, `exported_at`, xóa `export_error`;
  commit **sau từng việc**, để nếu dừng giữa chừng cũng không mất id trang đã tạo. Lỗi thì lưu `export_error` ngắn
  (không bao giờ chứa token) và làm tiếp việc sau. Cuối cùng đặt `export_state` = `done` / `partial` / `failed`.
- Chạy trên pool `JobRunner` có sẵn: `JobRunner.submit_export(meeting_id)`, gọi ở cuối
  `POST /meetings/{id}/confirm` (sau khi commit). Xác nhận vẫn trả lời ngay; việc chuyển chạy nền.
- Khi khởi động, `recover()`: các cuộc họp có `export_state = pending` được đưa lại vào hàng đợi (an toàn vì không tạo trùng).
- `POST /meetings/{id}/export/notion/retry` (chỉ chủ trì, khi `export_state` là `partial` hoặc `failed`) đưa lại vào hàng đợi.
- Notion không bao giờ nhận audio. Chỉ nhận tên việc, tên người, hạn chót, trích dẫn và tiêu đề cuộc họp.

### Chỉ xem sau khi chuyển
- `PATCH /meetings/{id}/tasks/{task_id}`, xóa/loại việc, đổi người phụ trách, `PATCH .../assignees/guest/{id}`:
  trả 409 `"the task is in Notion: change it there"` khi đã có `exported_at`.
- Vẫn cho sửa chữ trong transcript sau khi xác nhận, nhưng không thay đổi gì trên Notion (không đồng bộ, D20).
- `POST /meetings/{id}/tasks` (thêm việc) sau khi xác nhận: bị từ chối (409); việc bị sót thì thêm trên Notion.

### Bỏ phần quản lý việc trong app (bảng việc của D15, trạng thái làm việc của D17)
- Bỏ `PATCH /me/tasks/{meeting_id}/{task_id}` (trạng thái/ghi chú tiến độ) và
  `PATCH /meetings/{id}/tasks/{task_id}/assignees/guest/{guest_id}`; bỏ thông báo `task_done`; xác nhận không còn đặt
  `work_status = todo`.
- `GET /me/tasks`: bỏ các cột/đếm theo trạng thái; trả về các việc đã duyệt của tôi kèm `notion_url`, `exported_at`,
  cờ đang mở của tôi, cuộc họp và dự án; lọc theo `project_id`, `flag=open`.
- `backend/api/work.py`: bỏ `column()` / logic trạng thái làm việc; giữ `open_flags()` và hàm tạo item.
- `GET /projects/{id}/overview`: thay số đếm cần làm/xong theo thành viên bằng: số việc theo thành viên (tổng, đã
  chuyển, cờ đang mở), các cuộc họp, lịch họp sắp tới (kế hoạch 1), các biên bản mới nhất. Giữ `can_resolve_flags`.

### Cờ (thay đổi)
- `POST /me/tasks/{m}/{t}/flag`: chỉ khi việc đã chuyển và tôi là người phụ trách có tài khoản; nếu không thì 409 / 404.
  Giữ các lý do (`not_my_task`, `wrong_description`, `wrong_deadline`, `not_a_task`, `blocked`, `other`);
  giữ `note` và `suggested_user_id`. Vẫn rút cờ được.
- `POST /flags/{id}/resolve`: body chỉ còn `{reply?: string <= 500}`. Đặt `resolution = "resolved"`, báo cho người gắn
  cờ (`flag_resolved {task_title, by, reply}`). Bỏ các hành động keep/edit/reassign/remove: app không bao giờ sửa việc
  sau khi đã chuyển.
- `GET /flags`: giữ nguyên dạng, thêm `notion_url` cho mỗi việc để chủ trì mở thẳng Notion.
- Khách không gắn cờ được (D16, không đổi). Nhiều người phụ trách đều có thể gắn cờ riêng (D17, không đổi).

### Contract
- `docs/openapi.yaml` 0.3.0 -> 0.4.0 (chung với kế hoạch 1): các trường của task `notion_url`, `exported_at`,
  `export_error`; `export_state` của meeting; endpoint thử lại; dạng mới của `/me/tasks`; body mới khi xử lý cờ;
  các endpoint bị bỏ.
- `docs/api-contract.md` mục "Tasks after confirm". `tasks.schema.json` (đầu ra AI) **không** đổi.
- Docstring `backend/services/notify.py`: bỏ `task_done`, `task_reassigned`, `task_edited`; cập nhật `flag_resolved`.

## Kiểm thử (offline, không cần khóa Notion)
- `backend/tests/test_notion_export.py` dùng `FakeNotionClient` và một client có kịch bản:
  xác nhận -> mọi việc đã duyệt được chuyển, việc bị loại thì không; chạy lần hai không chuyển gì (không trùng);
  trang tìm thấy bằng `find_page` được dùng lại, không tạo trùng; một việc lỗi -> `partial` + `export_error`, thử lại
  chỉ chuyển việc đó; 429 rồi thành công; thông báo lỗi không bao giờ chứa token; khởi động lại thì `pending` được đưa
  lại vào hàng đợi.
- `HttpNotionClient` với httpx giả lập: header, cách điền thuộc tính (hạn chót có `time_zone`, hạn `null` -> không có
  date, nhiều người phụ trách -> multi_select, cắt 2000 ký tự).
- Chỉ xem: sửa/thêm/xóa/đổi người phụ trách trên việc đã chuyển -> 409.
- Cờ: gắn cờ trước khi chuyển -> 409; người không được giao gắn cờ -> 404; khách không gắn cờ được; xử lý kèm trả lời
  có gửi thông báo; các hành động cũ bị từ chối (422).
- Sửa `test_review.py`, `test_projects.py`, `test_e2e_flow.py`, `test_contract.py` vì bỏ trạng thái làm việc.
- Thủ công (Notion thật, một lần): xác nhận cuộc họp demo, kiểm tra trang và thuộc tính trên Notion, gắn cờ bằng
  tài khoản thành viên, xử lý bằng tài khoản chủ trì.

## Làm song song
Ba kế hoạch làm cùng lúc, mỗi kế hoạch một người. Luật chung (giống nhau ở cả ba kế hoạch):
1. **Contract trước, trong một PR.** Người làm kế hoạch 1 và 2 viết cả hai phần thay đổi contract (`docs/openapi.yaml`
   0.4.0, `docs/api-contract.md`) trong một PR; người làm kế hoạch 3 xem lại. Code backend và frontend bắt đầu khi PR này
   đã merge (mục tiêu: ngày 1). Phần Figma của kế hoạch 3 không cần chờ.
2. **Một nhánh tích hợp `d20`.** Mọi kế hoạch merge vào `d20`, không merge vào nhánh chính. `d20` chỉ vào nhánh chính khi
   cả ba kế hoạch đã xong và luồng "lên lịch -> tải lên -> duyệt -> xác nhận -> Notion -> gắn cờ -> xử lý" chạy được.
   Lý do: kế hoạch 2 bỏ các endpoint mà bảng việc hiện tại đang dùng, nên có kế hoạch 2 mà thiếu kế hoạch 3 thì app bị lỗi.
3. **Migration:** kế hoạch 1 là `0008`, kế hoạch 2 là `0009`. Ai merge sau thì đặt `down_revision` của mình trỏ tới
   revision của người kia, để chỉ có một head (`test_migrations.py` kiểm tra điều này).
4. **File dùng chung** (`backend/services/notify.py`, `backend/settings.py`, `.env.example`, `docs/test-checklist.md`):
   chỉ thêm dòng; không sắp xếp lại hay format lại, để merge cho dễ.
5. **Phần liên quan hai kế hoạch:** "lịch họp sắp tới" trên trang tổng quan dự án cần bảng của kế hoạch 1. Kế hoạch 2 tạm
   bỏ qua phần này; ai merge vào `d20` sau cùng thì thêm vào.

## Các bước (một người làm)
Kế hoạch này do một người làm: cài đặt Notion, backend và test. Màn hình nằm ở kế hoạch 3.
1. Viết phần thay đổi contract (`openapi.yaml`, `api-contract.md`); người làm kế hoạch 3 xem lại trước khi code.
2. Workspace Notion, integration và database với các thuộc tính ở trên; `.env` trên máy host.
3. Luật chỉ xem, bỏ các endpoint trạng thái/bảng việc, `/me/tasks` mới, đổi cờ, tổng quan dự án; sửa các test cũ.
4. `services/notion.py` + `services/export_notion.py` + job + endpoint thử lại, kèm `test_notion_export.py`.
5. Chạy thủ công với Notion thật; ghi kết quả vào `docs/test-checklist.md`.
Kết quả: một PR backend vào `d20`, `python -m pytest -q` chạy qua.

## An toàn khi demo
- `NOTION_MODE=fake` khi tập dượt không có mạng; UI ghi rõ. Trước buổi demo thật: chạy một lần chuyển thật trên server
  chung và mở sẵn tab Notion. Nếu hôm demo Notion bị lỗi, chuyển sang fake và nói rõ (D07).

## Ngoài phạm vi
Đọc dữ liệu từ Notion về app, cập nhật trang Notion sau khi đã chuyển, xóa trang Notion khi xóa cuộc họp (hộp thoại
xóa cuộc họp ghi rõ trang Notion vẫn còn), tài khoản Notion cho từng người, công cụ khác (Trello, Jira).
