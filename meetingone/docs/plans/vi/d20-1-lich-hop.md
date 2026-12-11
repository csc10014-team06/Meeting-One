# D20 kế hoạch 1 — Lên lịch họp (sự kiện Google Calendar + link Meet)

> Bản tiếng Việt của `docs/plans/d20-1-planned-meetings.md`. Nếu hai bản khác nhau, **bản tiếng Anh là bản chính**.

Quyết định: `docs/decisions.md` D20 (1). Trạng thái: kế hoạch, chưa làm. Một người làm (cài đặt Google + backend); người làm kế hoạch 3 xem lại phần contract.

## Mục tiêu
Thành viên lên lịch một cuộc họp trong MeetingOne. App tạo một sự kiện trên Google Calendar, có link Google Meet và
danh sách người tham dự. Google tự gửi e-mail mời. Sau buổi họp, người dùng tải bản ghi lên và gắn với lịch họp đó,
để lịch họp, bản ghi, biên bản và các việc nằm cùng một chỗ.

## Người dùng thấy gì (tiêu chí nghiệm thu)
1. Form "Lên lịch họp": tiêu đề, dự án (không bắt buộc), ngày, giờ bắt đầu, giờ kết thúc, người tham dự, nội dung
   (không bắt buộc). Chọn dự án thì các thành viên dự án được chọn sẵn; có thể bỏ hoặc thêm người (chỉ tài khoản trong nhóm).
2. Khi lưu: lịch họp được lưu, và một sự kiện Calendar có link Meet được tạo. Trang lịch họp hiện link Meet,
   link Google Calendar, người tham dự và thời gian.
3. Mỗi người tham dự nhận e-mail mời của Google (có link Meet) và một thông báo (chuông) trong app.
4. Người tạo lịch có thể sửa giờ/người tham dự (sự kiện được cập nhật, Google gửi e-mail báo thay đổi) hoặc hủy lịch
   (sự kiện bị hủy, Google gửi e-mail cho người tham dự).
5. Danh sách "Sắp diễn ra" (trang chủ và trang dự án) hiện các cuộc họp chưa diễn ra.
6. Sau giờ bắt đầu, lịch họp hiện nút "Tải bản ghi lên". Tải lên từ đó sẽ gắn cuộc họp mới với lịch họp và
   điền sẵn tiêu đề, dự án, người tham gia.
7. Nếu không kết nối được Google, lịch họp vẫn được lưu với trạng thái "Chưa tạo được lịch Google" và nút Thử lại.
   Không mất dữ liệu và không tự thử lại liên tục.

## Nhắc lịch: Google làm gì và không làm gì
- `sendUpdates=all` làm Google gửi e-mail mời cho mọi người tham dự (và e-mail khi đổi giờ/hủy).
- Cài đặt `reminders` của sự kiện **chỉ áp dụng cho lịch của người tổ chức**. Người tham dự được nhắc theo cài đặt
  mặc định Google Calendar của chính họ (thường là thông báo bật lên 10 phút trước; chỉ có e-mail nếu họ tự bật).
- Vì vậy app chỉ hứa "e-mail mời + nhắc lịch theo cài đặt Calendar của từng người", không hứa "gửi e-mail X phút trước".
  Muốn app tự gửi e-mail nhắc thì cần một quyết định mới (D20 giữ nguyên "app không tự gửi e-mail").

## Thiết kế
### Tài khoản Google và xác thực
- Một **tài khoản Google chung của nhóm** là người tổ chức mọi sự kiện (đơn giản nhất; người dùng không cần đăng nhập Google).
  Service account không mời được người tham dự và không tạo được link Meet trên Gmail miễn phí, nên dùng OAuth với
  refresh token của tài khoản chung đó.
- Scope: chỉ `https://www.googleapis.com/auth/calendar.events`.
- Lệnh chạy một lần `python -m backend.admin google-auth` (OAuth kiểu installed-app trên máy host), không in bí mật ra
  terminal, ghi `GOOGLE_REFRESH_TOKEN` vào `.env`.
- Các khóa trong `.env` (thêm tên vào `.env.example`, giá trị không bao giờ commit): `GOOGLE_CLIENT_ID`,
  `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, `GOOGLE_CALENDAR_ID` (mặc định `primary`),
  `CALENDAR_MODE=auto|fake|real` (giống `PIPELINE`: auto = real khi đủ ba khóa Google, ngược lại fake).
- Rủi ro: khi app OAuth của Google còn ở trạng thái "Testing", refresh token **hết hạn sau 7 ngày**. Hoặc publish app
  (cảnh báo "chưa xác minh" vẫn ổn với 7 người), hoặc chạy lại `google-auth` trước mỗi buổi demo. Ghi điều này vào
  `docs/demo-runbook.md`.

### Dữ liệu (migration `0008_meeting_plans`, xem "Làm song song")
```
meeting_plans
  plan_id            INTEGER PK
  title              TEXT NOT NULL
  agenda             TEXT NULL            (<= 2000 ký tự)
  project_id         INTEGER NULL FK projects ON DELETE SET NULL
  organizer_user_id  INTEGER NULL FK users ON DELETE SET NULL
  starts_at          TEXT NOT NULL        giờ địa phương 'YYYY-MM-DDTHH:MM' (cùng kiểu với hạn chót D10)
  ends_at            TEXT NOT NULL        > starts_at
  timezone           TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh'
  status             TEXT NOT NULL        planned | cancelled
  calendar_state     TEXT NOT NULL        pending | created | failed | fake
  calendar_error     TEXT NULL            thông báo ngắn, không bao giờ chứa token
  google_event_id    TEXT NULL
  meet_url           TEXT NULL
  calendar_url       TEXT NULL            htmlLink của sự kiện
  meeting_id         TEXT NULL FK meetings ON DELETE SET NULL   (bản ghi đã tải lên)
  created_at, updated_at
meeting_plan_attendees
  plan_id  FK meeting_plans ON DELETE CASCADE, user_id FK users ON DELETE CASCADE, PK (plan_id, user_id)
```
Lịch họp tách riêng khỏi bảng `meetings` có chủ ý: mỗi dòng `meetings` có audio và trạng thái pipeline, còn lịch họp thì không.
Khách (D16) không có e-mail nên không mời qua Calendar được; họ vẫn được thêm vào cuộc họp khi tải bản ghi như hiện nay.

### Backend
- `backend/services/calendar.py`: protocol `CalendarClient` với `create_event`, `update_event`, `cancel_event`;
  `GoogleCalendarClient` (httpx, làm mới token, timeout 15 giây, lỗi thì raise `CalendarError` với thông báo ngắn) và
  `FakeCalendarClient` (trả về `https://meet.google.com/fake-xxxx`, `calendar_state = fake`, UI ghi rõ
  "Lịch thử (không gửi lời mời)" — D07: kết quả giả phải được ghi rõ).
- Lệnh tạo: `POST calendars/{id}/events?conferenceDataVersion=1&sendUpdates=all` với `summary`, `description`
  (nội dung + link về trang lịch họp), `start/end {dateTime, timeZone}`, `attendees [{email}]`,
  `conferenceData.createRequest {requestId: uuid4, conferenceSolutionKey: {type: "hangoutsMeet"}}`.
  Lấy `hangoutLink` và `htmlLink` từ kết quả trả về.
- Sửa: `PATCH .../events/{eventId}?sendUpdates=all`. Hủy: `DELETE .../events/{eventId}?sendUpdates=all`.
- Lời gọi Google chạy ngay trong request (một lần gọi, khoảng 1 giây). Nếu có `CalendarError`, lịch họp vẫn được lưu với
  `calendar_state = failed`; API trả 201 kèm trạng thái đó (không trả 500). Không có vòng lặp tự thử lại chạy nền.
- Router mới `backend/api/plans.py`:
  | Method | Path | Ai được dùng | Ghi chú |
  |---|---|---|---|
  | POST | `/meeting-plans` | mọi người đã đăng nhập (thành người tổ chức) | 1-50 người tham dự, đều là user có sẵn; người tổ chức tự được thêm; nếu có `project_id` thì người tạo phải là thành viên dự án |
  | GET | `/meeting-plans?from=&to=&project_id=` | người tổ chức, người tham dự, thành viên dự án | mặc định: các lịch sắp tới, sắp xếp theo `starts_at` |
  | GET | `/meeting-plans/{id}` | như trên | kèm người tham dự và `meeting_id` đã gắn |
  | PATCH | `/meeting-plans/{id}` | người tổ chức | tiêu đề, nội dung, thời gian, người tham dự; cập nhật sự kiện |
  | POST | `/meeting-plans/{id}/cancel` | người tổ chức | đặt `cancelled`, hủy sự kiện |
  | POST | `/meeting-plans/{id}/calendar/retry` | người tổ chức | chỉ khi `calendar_state = failed` |
- `POST /meetings` (tải bản ghi) nhận thêm trường `plan_id` (không bắt buộc): chỉ người tổ chức hoặc người tham dự,
  lịch họp chưa bị hủy và chưa gắn bản ghi nào. Nó điền sẵn tiêu đề/dự án và thêm người tham dự làm participants.
- Thông báo chuông (trong app, `services/notify.py`): `meeting_planned {title, starts_at, by}`,
  `meeting_plan_changed {title, starts_at, by}`, `meeting_plan_cancelled {title, by}` cho người tham dự (trừ người tổ chức).
- Kiểm tra dữ liệu: thời gian dạng `YYYY-MM-DDTHH:MM`, `ends_at > starts_at`, dài tối đa 8 giờ, tiêu đề 1-200 ký tự,
  không trùng người tham dự. Lỗi dùng các hàm có sẵn (`invalid`, `conflict`, `not_found`).
- Không bao giờ log token hay toàn bộ phản hồi của Google; chỉ log id lịch họp và mã HTTP.

### Contract
- `docs/openapi.yaml` 0.3.1 -> 0.4.0 (chung với kế hoạch 2): `MeetingPlan`, `MeetingPlanIn`, các endpoint trên,
  `plan_id` trong form tải lên, các loại thông báo mới. Sau đó chạy `npm run gen:api` trong `frontend/`.
- `docs/api-contract.md`: thêm một mục "Planned meetings". Cả hai file cần người review (contract giữa các thành viên).

## Kiểm thử (offline, không cần khóa Google)
- `backend/tests/test_plans.py` dùng `FakeCalendarClient` và một `FailingCalendarClient`:
  tạo/xem danh sách/xem/sửa/hủy, quyền (người không tham dự nhận 404, người không phải tổ chức sửa nhận 403),
  kiểm tra dữ liệu (kết thúc trước bắt đầu, user không tồn tại, không phải thành viên dự án), Calendar lỗi -> 201 với
  `failed`, thử lại -> `created`, tải lên với `plan_id` thì gắn và điền sẵn, tải lần hai cùng lịch -> 409, lịch đã hủy -> 409.
- Unit test `GoogleCalendarClient` với httpx giả lập: request có `conferenceDataVersion=1`, `sendUpdates=all`,
  `hangoutsMeet`, e-mail người tham dự; lỗi 401 thành `CalendarError` và thông báo không chứa token.
- `test_migrations.py`: 0008 lên/xuống.
- Thủ công (tài khoản thật, một lần): tạo lịch với 2 bạn, kiểm tra cả hai nhận e-mail mời có link Meet, đổi giờ,
  hủy. Ghi kết quả vào `docs/test-checklist.md`.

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
Kế hoạch này do một người làm: cài đặt Google, backend và test. Màn hình nằm ở kế hoạch 3.
1. Viết phần thay đổi contract (`openapi.yaml`, `api-contract.md`); người làm kế hoạch 3 xem lại trước khi code.
2. Project Google Cloud, OAuth client, tài khoản Google chung, lệnh `google-auth`, ghi chú trong `docs/demo-runbook.md`.
3. `services/calendar.py` (client Google + client giả) kèm test với httpx giả lập.
4. Migration, models, router `plans.py`, `plan_id` khi tải lên, thông báo, kèm `test_plans.py`.
5. Kiểm tra thủ công với lời mời thật; ghi kết quả vào `docs/test-checklist.md`.
Kết quả: một PR backend vào `d20`, `python -m pytest -q` chạy qua.

## Ngoài phạm vi
App tự gửi e-mail, đăng nhập Google cho từng người, họp định kỳ, xem lịch rảnh của người tham dự, vào hoặc ghi âm
cuộc gọi Meet (D08), đồng bộ ngược các thay đổi làm trực tiếp trên Google Calendar về app.
