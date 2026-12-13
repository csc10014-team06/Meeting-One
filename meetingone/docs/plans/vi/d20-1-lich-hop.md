# D20 kế hoạch 1 — Lên lịch họp (link Google Meet + e-mail do app gửi)

> Bản tiếng Việt của `docs/plans/d20-1-planned-meetings.md`. Nếu hai bản khác nhau, **bản tiếng Anh là bản chính**.

Quyết định: `docs/decisions.md` D20 (1), được thay đổi bởi **D21** (không dùng Google Calendar; app tự gửi e-mail).
Trạng thái: đang làm, cập nhật 13/12. Phần backend đầu tiên nằm trong PR #20 (`dieu/planned-meetings`); phần còn lại ở
mục "Còn phải làm". Một người làm (cài đặt Google + SMTP + backend); người làm kế hoạch 3 xem lại phần contract.

## Mục tiêu
Thành viên lên lịch một cuộc họp trong MeetingOne. App tạo link Google Meet và gửi e-mail cho mọi người tham dự: thư
mời, thư báo thay đổi, thư báo hủy, và thư nhắc 60 phút trước giờ họp. Sau buổi họp, người dùng tải bản ghi lên và gắn
với lịch họp đó, để lịch họp, bản ghi, biên bản và các việc nằm cùng một chỗ.

## Người dùng thấy gì (tiêu chí nghiệm thu)
1. Form "Lên lịch họp": tiêu đề, dự án (không bắt buộc), ngày, giờ bắt đầu, giờ kết thúc, người tham dự, nội dung
   (không bắt buộc), link Meet (không bắt buộc; để trống thì app tự tạo). Chọn dự án thì các thành viên dự án được chọn
   sẵn; có thể bỏ hoặc thêm người (chỉ tài khoản trong nhóm).
2. Khi lưu: lịch họp được lưu kèm link Meet. Trang lịch họp hiện link Meet, người tham dự, nội dung và thời gian.
3. Mỗi người tham dự (kể cả người tổ chức) nhận e-mail mời có link Meet, và một thông báo chuông trong app (người tổ
   chức không nhận chuông).
4. Trước giờ họp, người tổ chức sửa được tiêu đề/nội dung/giờ/người tham dự/link Meet: người còn trong lịch nhận thư
   "thay đổi", người mới nhận thư mời, người bị rút nhận thư "không còn trong lịch". Hủy lịch thì mọi người nhận thư hủy.
5. 60 phút trước giờ họp, mọi người tham dự nhận thư nhắc (bỏ qua nếu lịch được tạo khi còn chưa tới 60 phút). Thư chưa
   gửi hết hạn lúc bắt đầu họp; thư mới thay cho thư cũ chưa gửi.
6. Danh sách "Sắp diễn ra" (trang chủ và trang dự án) hiện các cuộc họp chưa bắt đầu và chưa bị hủy.
7. Sau giờ bắt đầu, lịch họp hiện nút "Tải bản ghi lên". Tải lên từ đó sẽ gắn cuộc họp mới với lịch họp và điền sẵn
   tiêu đề, dự án, người tham gia.
8. Nếu không kết nối được Google Meet, lịch họp vẫn được lưu, trang hiện "Chưa tạo được link Meet" với nút Thử lại (hoặc
   người tổ chức dán link). Nếu SMTP lỗi, thư nằm chờ trong hàng đợi và được gửi lại với thời gian chờ tăng dần.
   Không mất dữ liệu, và request không bao giờ lỗi vì Google hay SMTP.

## E-mail (D21)
| Loại | Khi nào | Gửi cho | Link Meet |
|---|---|---|---|
| `invite` | tạo lịch; thêm người; tạo link Meet khi thư mời của họ chưa gửi | người mới | có (hoặc "gửi sau") |
| `changed` | đổi tiêu đề, nội dung, giờ hoặc link Meet | người vẫn trong lịch | có |
| `removed` | rút người khỏi lịch | người bị rút (tiêu đề/giờ cũ) | không |
| `cancelled` | hủy lịch | mọi người tham dự | không |
| `reminder` | `starts_at - 60 phút` | mọi người tham dự | có |
- Chỉ đổi dự án thì không gửi gì. Thư mới xóa các thư cũ chưa gửi của lịch đó (trừ thư `removed`).
- Mọi thư của lịch họp hết hạn lúc `starts_at`. Tài khoản có domain dành riêng (`.test`, `example.com`, ...) không bao giờ nhận thư.
- Nội dung thư gồm bản chữ thường + HTML từ một mẫu; mọi chữ người dùng nhập đều được escape; link chỉ tới
  `https://meet.google.com/` và `APP_URL`. Tiêu đề thư gộp khoảng trắng (không chèn được header).

## Thiết kế
### Tài khoản và bí mật
- **Meet:** một tài khoản Google chung của nhóm sở hữu mọi phòng Meet. Gọi Meet REST API
  `POST https://meet.googleapis.com/v2/spaces` với `accessType: OPEN` (chủ phòng không có trong cuộc gọi để duyệt người
  vào; D21 chấp nhận ai có link cũng vào được). Refresh token OAuth của tài khoản đó, chỉ scope
  `https://www.googleapis.com/auth/meetings.space.created`.
- **Mail:** SMTP (Gmail với App Password dùng được). `SMTP_PORT=465` = TLS ngay từ đầu; cổng khác thì dùng STARTTLS.
- Các khóa trong `.env` (tên có trong `.env.example`, giá trị không bao giờ commit): `SMTP_HOST`, `SMTP_PORT`,
  `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`, `MAIL_FROM_NAME`, `APP_URL`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
  `GOOGLE_REFRESH_TOKEN`. `SMTP_HOST` trống = tắt mail; thiếu một khóa Google = tắt Meet. Cả hai đều không bắt buộc.
- Kiểm tra: `python -m backend.admin mail-test <email>` và `python -m backend.admin meet-test`.
- Rủi ro: khi app OAuth của Google còn ở trạng thái "Testing", refresh token **hết hạn sau 7 ngày**. Publish app hoặc
  lấy token mới trước mỗi buổi demo; ghi điều này vào `docs/demo-runbook.md`.
- Rủi ro: nội dung thư có tiêu đề, nội dung họp và tên người; nhà cung cấp SMTP là bên xử lý được phép (D21/D06).

### Dữ liệu (migration `0008_meeting_plans`, xem "Làm song song")
```
meeting_plans
  plan_id            INTEGER PK
  title              TEXT NOT NULL
  agenda             TEXT NULL            (<= 2000 ký tự)
  project_id         INTEGER NULL FK projects ON DELETE SET NULL
  organizer_user_id  INTEGER NULL FK users ON DELETE SET NULL
  starts_at          TEXT NOT NULL        giờ địa phương 'YYYY-MM-DDTHH:MM', Asia/Ho_Chi_Minh (cùng kiểu với hạn chót D10)
  ends_at            TEXT NOT NULL        > starts_at, tối đa 8 giờ sau
  status             TEXT NOT NULL        planned | cancelled
  meet_url           TEXT NULL
  meet_state         TEXT NOT NULL        none | created | manual | failed       (CẦN LÀM)
  meet_error         TEXT NULL            thông báo ngắn, không bao giờ chứa token (CẦN LÀM)
  meeting_id         TEXT NULL FK meetings ON DELETE SET NULL (bản ghi đã tải lên) (CẦN LÀM)
  created_at, updated_at
meeting_plan_attendees
  plan_id  FK meeting_plans ON DELETE CASCADE, user_id FK users ON DELETE CASCADE, PK (plan_id, user_id)
email_outbox
  email_id PK, user_id FK users CASCADE, plan_id FK meeting_plans CASCADE NULL,
  kind TEXT NOT NULL (invite|changed|removed|cancelled|reminder|test)              (CẦN LÀM)
  subject, body_text, body_html, created_at, next_try_at, expires_at, attempts, sent_at, last_error
```
Lịch họp tách riêng khỏi bảng `meetings` có chủ ý: mỗi dòng `meetings` có audio và trạng thái pipeline, còn lịch họp thì không.
Khách (D16) không có e-mail nên không mời được; họ vẫn được thêm vào cuộc họp khi tải bản ghi như hiện nay.
Migration chưa merge, nên các cột CẦN LÀM thêm thẳng vào `0008` (không tạo migration mới).

### Backend
- `backend/services/meet.py`: `create_link(cfg)` (làm mới token + tạo phòng, timeout 10 giây, lỗi thì raise
  `MeetError` với thông báo ngắn, không bao giờ chứa token). Đã xong.
- `backend/services/mail.py`: `render`, `enqueue` (thêm một dòng vào hàng đợi trong transaction của người gọi, không
  gọi mạng), và thread nền `Mailer` (30 giây một lần, mỗi lần 50 thư, chờ `5 phút * 2^attempts`, tối đa 5 lần, nghỉ
  5 phút khi không kết nối được SMTP). Đã xong. Cần làm: chọn và xóa thư theo `kind` thay vì theo đầu tiêu đề; mất kết
  nối giữa chừng cũng tính là một lần thử; xóa thư đã gửi quá 30 ngày.
- `backend/services/plan_mail.py`: các luật e-mail ở trên. Đã xong.
- Router `backend/api/plans.py`:
  | Method | Path | Ai được dùng | Ghi chú |
  |---|---|---|---|
  | POST | `/meeting-plans` | mọi người đã đăng nhập (thành người tổ chức) | 1-50 người tham dự, đều là user có sẵn; người tổ chức tự được thêm; có `project_id` thì người tạo phải là thành viên; tự tạo link Meet nếu không có |
  | GET | `/meeting-plans?from=&to=&project_id=&include_cancelled=` | người tổ chức, người tham dự, thành viên dự án | mặc định (CẦN LÀM): sắp tới và chưa hủy, sắp theo `starts_at`; `from`/`to` = `YYYY-MM-DD` |
  | GET | `/meeting-plans/{id}` | như trên | kèm người tham dự, `meet_state` và `meeting_id` đã gắn (CẦN LÀM) |
  | PATCH | `/meeting-plans/{id}` | người tổ chức, trước giờ họp | tiêu đề, nội dung, dự án, thời gian, người tham dự, link Meet |
  | POST | `/meeting-plans/{id}/cancel` | người tổ chức, trước giờ họp | đặt `cancelled`, gửi thư cho mọi người |
  | POST | `/meeting-plans/{id}/meet-link` | người tổ chức | khi chưa có link; lỗi thì `503 meet_failed` |
- Lời gọi Google chạy ngay trong request, sau khi đã commit transaction ghi đang mở (không khóa SQLite). Lỗi Meet không
  làm hỏng việc tạo lịch: lịch được lưu với `meet_state = failed` (CẦN LÀM: hiện chỉ ghi log).
- CẦN LÀM: `POST /meetings` (tải bản ghi) nhận thêm trường `plan_id` (không bắt buộc): chỉ người tổ chức hoặc người
  tham dự, lịch chưa hủy, đã tới giờ và chưa gắn bản ghi nào (nếu không thì 409). Nó điền sẵn tiêu đề/dự án và thêm
  người tham dự làm participants.
- CẦN LÀM: thông báo chuông (`services/notify.py`): `meeting_planned {title, starts_at, by}`,
  `meeting_plan_changed {title, starts_at, by}`, `meeting_plan_cancelled {title, by}` cho người tham dự (trừ người tổ chức).
- Kiểm tra dữ liệu: thời gian dạng `YYYY-MM-DDTHH:MM`, bắt đầu trong tương lai, `ends_at > starts_at`, dài tối đa 8 giờ,
  tiêu đề 1-200 ký tự, người tham dự không trùng, link Meet chỉ `https://meet.google.com/...`.
- Không bao giờ log token, mật khẩu, người nhận hay nội dung thư; chỉ log id lịch/thư và mã HTTP/SMTP.
- Mỗi process có một `Mailer`: chạy server với một worker (các script hiện tại đã như vậy).

### Contract
- `docs/openapi.yaml` 0.3.1 -> 0.4.0 (chung với kế hoạch 2): `MeetingPlan`, `MeetingPlanCreate`, `MeetingPlanUpdate`,
  các endpoint trên, `meet_failed`; CẦN LÀM: `meet_state`, `meeting_id`, `plan_id` trong form tải lên, các loại thông
  báo mới. Sau đó chạy `npm run gen:api` trong `frontend/`.
- `docs/api-contract.md`: mục "v0.4: planned meetings". Cả hai file cần người review (contract giữa các thành viên).

## Kiểm thử (offline, không cần khóa Google, không cần máy chủ SMTP)
- `backend/tests/test_plans.py`: tạo/xem danh sách/xem/sửa/hủy, quyền (người ngoài 404, không phải người tổ chức 403),
  kiểm tra dữ liệu, luật e-mail theo từng thay đổi, lỗi Meet vẫn giữ lịch, không khóa DB khi gọi Meet. Đã xong.
  CẦN LÀM: `meet_state = failed` rồi thử lại -> `created`; danh sách mặc định ẩn lịch cũ và lịch đã hủy; tải lên với
  `plan_id` thì gắn và điền sẵn, tải lần hai cùng lịch -> 409, lịch đã hủy -> 409; thông báo chuông.
- `backend/tests/test_mail.py` (SMTP giả): escape khi render, thời gian chờ, domain dành riêng, nghỉ khi lỗi kết nối,
  lỗi không chứa bí mật. Đã xong. `backend/tests/test_meet.py` (HTTP giả lập): gọi token + tạo phòng, lỗi không chứa
  bí mật. Đã xong.
- `test_migrations.py`: 0008 lên/xuống. Đã xong.
- Thủ công (tài khoản thật, một lần): lịch với 2 bạn, cả hai nhận thư mời có link Meet dùng được, đổi giờ (thư thay
  đổi), rút một người (thư rút), hủy, và thư nhắc 60 phút trước. Ghi kết quả vào `docs/test-checklist.md`.

## Làm song song
Ba kế hoạch làm cùng lúc, mỗi kế hoạch một người. Luật chung (giống nhau ở cả ba kế hoạch):
1. **Contract trước, trong một PR.** Người làm kế hoạch 1 và 2 viết cả hai phần thay đổi contract (`docs/openapi.yaml`
   0.4.0, `docs/api-contract.md`) trong một PR; người làm kế hoạch 3 xem lại. Code backend và frontend bắt đầu khi PR này
   đã merge (mục tiêu: ngày 1). Phần Figma của kế hoạch 3 không cần chờ.
2. **Một nhánh tích hợp `d20`.** Mọi kế hoạch merge vào `d20`, không merge vào nhánh chính. `d20` chỉ vào nhánh chính khi
   cả ba kế hoạch đã xong và luồng "lên lịch -> tải lên -> duyệt -> xác nhận -> Notion -> gắn cờ -> xử lý" chạy được.
   Lý do: kế hoạch 2 khóa các việc đã chuyển sang Notion và đổi body xử lý cờ mà trang Cần xử lý hiện tại đang dùng,
   nên có kế hoạch 2 mà thiếu kế hoạch 3 thì app bị lỗi.
3. **Migration:** kế hoạch 1 là `0008`, kế hoạch 2 là `0009`. Ai merge sau thì đặt `down_revision` của mình trỏ tới
   revision của người kia, để chỉ có một head (`test_migrations.py` kiểm tra điều này).
4. **File dùng chung** (`backend/services/notify.py`, `backend/settings.py`, `.env.example`, `docs/test-checklist.md`):
   chỉ thêm dòng; không sắp xếp lại hay format lại, để merge cho dễ.
5. **Phần liên quan hai kế hoạch:** "lịch họp sắp tới" trên trang tổng quan dự án cần bảng của kế hoạch 1. Kế hoạch 2 tạm
   bỏ qua phần này; ai merge vào `d20` sau cùng thì thêm vào.

## Các bước (một người làm)
Kế hoạch này do một người làm: cài đặt Google + SMTP, backend và test. Màn hình nằm ở kế hoạch 3.
1. Thay đổi contract (`openapi.yaml`, `api-contract.md`); người làm kế hoạch 3 xem lại. Đã có trong PR #20, cần review.
2. Project Google Cloud, Meet REST API, OAuth client, tài khoản chung; tài khoản SMTP; ghi chú vào `docs/demo-runbook.md`.
3. `services/meet.py`, `services/mail.py`, `services/plan_mail.py` kèm test. Đã xong.
4. Migration, models, router `plans.py` kèm `test_plans.py`. Đã xong.
5. Còn phải làm: cột `kind`, `meet_state`, danh sách mặc định chỉ lịch sắp tới, `plan_id` khi tải lên + `meeting_id`,
   thông báo chuông, dọn hàng đợi thư, cập nhật contract.
6. Kiểm tra thủ công với e-mail thật; ghi kết quả vào `docs/test-checklist.md`.
Kết quả: PR backend vào `d20`, `python -m pytest -q` chạy qua.

## Ngoài phạm vi
Đăng nhập Google cho từng người, sự kiện Google Calendar hay file `.ics` đính kèm, họp định kỳ, xem lịch rảnh của người
tham dự, vào hoặc ghi âm cuộc gọi Meet (D08), e-mail khác ngoài các thư lên lịch họp của D21, trang hủy đăng ký nhận thư.
