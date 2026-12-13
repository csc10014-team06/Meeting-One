# Hướng dẫn: lên lịch họp, tự tạo link Meet, gửi email

Nhánh: `dieu/planned-meetings`. Mô tả API đầy đủ: [api-contract.md](api-contract.md) (mục v0.4) và [openapi.yaml](openapi.yaml).

## Tính năng làm gì
1. Host tạo lịch họp trong MeetingOne.
2. App tự tạo link Google Meet. Không tạo sự kiện trên Google Calendar, host và thành viên không phải đăng nhập Google.
3. Mọi người trong lịch, kể cả host, nhận email mời có link Meet.
4. Trước giờ họp 1 tiếng, mọi người nhận email nhắc.
5. Đổi giờ, đổi nội dung, rút người hoặc huỷ lịch thì người liên quan nhận email báo.

Phần này **mới có backend, chưa có màn hình**. Hiện thao tác qua trang `/api/v1/docs`.

| Bạn cần | Đọc phần |
|---|---|
| Chạy app có gửi mail và tạo link Meet | 1 và 2 |
| Làm màn hình lịch họp | 3 |
| Gửi email khác, ví dụ email về task | 4 |
| Xử lý lỗi | 5 |

## 1. Cài đặt `.env`
Tạo `meetingone/.env` từ `.env.example` nếu chưa có. Điền vào **đúng các dòng có sẵn**, đừng dán thêm dòng trùng tên xuống
cuối file: app lấy dòng đầu tiên, kể cả khi dòng đó trống. Sửa xong phải khởi động lại app.

Không commit `.env`, không gửi mật khẩu hay token trong nhóm chat.

### Gửi email (SMTP)
```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=<Gmail dùng để gửi>
SMTP_PASSWORD=<App Password 16 ký tự, viết liền>
MAIL_FROM_NAME=MeetingOne
APP_URL=<địa chỉ app, để trống thì dùng SHARE_URL hoặc http://localhost:8000>
```
App Password khác mật khẩu Gmail. Bật xác minh 2 bước rồi tạo tại https://myaccount.google.com/apppasswords.
Để trống `SMTP_HOST` thì app không gửi email, các phần khác vẫn chạy.

### Tự tạo link Meet
```
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...
GOOGLE_REFRESH_TOKEN=...
```
1. Trong Google Cloud, chọn project rồi bật **Google Meet REST API**.
2. Vào Google Auth Platform > Clients, tạo client loại **Web application** với redirect URI
   `https://developers.google.com/oauthplayground` (không có `/` ở cuối).
3. Mở https://developers.google.com/oauthplayground, bấm bánh răng, tích **Use your own OAuth credentials**, dán Client ID và Secret.
4. Ở Step 1, nhập scope `https://www.googleapis.com/auth/meetings.space.created`, bấm **Authorize APIs** và đăng nhập tài khoản
   Google sẽ sở hữu các phòng Meet.
5. Ở Step 2, bấm **Exchange authorization code for tokens** và chép **Refresh token**.

Nếu app Google còn ở trạng thái "Testing", tài khoản đó phải nằm trong Test users và token hết hạn sau 7 ngày.
Để trống 3 dòng này thì app không tự tạo link; host vẫn dán link Meet tay được.

### Kiểm tra cài đặt
Chạy trong thư mục `meetingone/`:
```powershell
.\.venv\Scripts\python -m backend.admin mail-test <email của bạn>
.\.venv\Scripts\python -m backend.admin meet-test
```
Kết quả đúng: lệnh đầu in `sent`, lệnh sau in một link `https://meet.google.com/...`.

## 2. Chạy thử
```powershell
powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
```
1. Đăng ký vài tài khoản bằng email thật. Các tài khoản demo `@meetingone.test` không nhận được mail.
   Với Gmail, có thể dùng `ten+a@gmail.com`, `ten+b@gmail.com`: mail đều về `ten@gmail.com`.
2. Đăng nhập tài khoản host, mở http://127.0.0.1:8000/api/v1/docs trong cùng trình duyệt.
3. Chạy `GET /users` để lấy `user_id`.
4. Chạy `POST /meeting-plans`, thay ngày giờ và `user_id`:
```json
{
  "title": "Họp nhóm",
  "starts_at": "2026-12-20T20:00",
  "ends_at": "2026-12-20T21:00",
  "attendee_ids": [2, 3]
}
```
Kết quả đúng: mã `201`, `meet_url` có link, email mời tới trong khoảng 30 giây (xem cả mục Spam).
Muốn xem email nhắc ngay, đặt giờ họp cách hiện tại khoảng 62 phút.

## 3. Cho người làm giao diện
Mọi đường dẫn đều bắt đầu bằng `/api/v1`. Kiểu dữ liệu đã có sẵn trong `frontend/src/api/schema.d.ts` (`MeetingPlan`,
`MeetingPlanCreate`, `MeetingPlanUpdate`).

| Việc | API | Ai dùng được |
|---|---|---|
| Tạo lịch | `POST /meeting-plans` | Mọi người đã đăng nhập; người tạo là host |
| Danh sách, cho calendar | `GET /meeting-plans?from=2026-12-01&to=2026-12-31&project_id=2` | Host, người được mời, thành viên project |
| Chi tiết | `GET /meeting-plans/{plan_id}` | Như trên |
| Sửa | `PATCH /meeting-plans/{plan_id}` | Host |
| Huỷ | `POST /meeting-plans/{plan_id}/cancel` | Host |
| Tạo link Meet khi chưa có | `POST /meeting-plans/{plan_id}/meet-link` | Host |

`from`, `to` và `project_id` đều không bắt buộc; không lọc theo project thì bỏ hẳn `project_id`, đừng gửi giá trị rỗng.

Cần nhớ khi làm màn hình:
- `starts_at` và `ends_at` là giờ Việt Nam dạng `YYYY-MM-DDTHH:MM`, không có múi giờ. Giờ bắt đầu phải ở tương lai, cuộc họp dài tối đa 8 tiếng.
- `attendee_ids` khi sửa là **toàn bộ danh sách mới**, không phải phần thêm vào. Host luôn được tự thêm.
- `meet_url` có thể là `null` nếu Google lỗi hoặc chưa cài đặt. Nên hiện nút "Tạo link Meet" và ô dán link tay.
  Chỉ nhận link `https://meet.google.com/...`.
- `my_role` (`organizer`, `attendee`, `member`) cho biết có hiện nút Sửa và Huỷ hay không.
- Danh sách có cả lịch đã huỷ (`status` là `cancelled`); giao diện tự ẩn hoặc gạch ngang.

| Mã lỗi | Nghĩa |
|---|---|
| 403 | Không phải host |
| 404 | Không có lịch này, hoặc không được xem |
| 409 | Lịch đã huỷ, đã bắt đầu, hoặc đã có link Meet |
| 422 | Dữ liệu sai; tên ô sai nằm trong `error.details.field`, hoặc trong `error.details.errors` |
| 503 | Google không tạo được link Meet (`meet_failed`) |

## 4. Gửi email khác, ví dụ email về task
Dùng hai hàm trong `backend/services/mail.py`. Hàng đợi tự gửi và tự thử lại khi lỗi.
```python
from ..services import mail

if cfg.mail_on:
    text, html = mail.render(
        user.display_name,
        "Bạn có công việc mới",                                       # tiêu đề lớn trong mail
        "Công việc sau vừa được giao cho bạn:",                       # câu mở đầu
        [("Công việc", task.title), ("Hạn", "20/12/2026")],           # các dòng thông tin
        ("Mở MeetingOne", cfg.app_url),                               # nút bấm
    )
    mail.enqueue(s, user.user_id, mail.subject_line(f"Công việc mới: {task.title}"), text, html)
```
- `s` là session database, `cfg` lấy bằng `Depends(settings)` từ `backend/api/deps.py`.
- Mail chỉ được gửi sau khi `s` được commit.
- `enqueue` nhận thêm `send_at` (gửi sau) và `expires_at` (quá giờ thì không gửi nữa), đều là giờ UTC dạng `2026-12-20T13:00:00.000Z`.
- `render` đã xử lý ký tự HTML, không cần tự escape.
- Chỉ đưa tên, tiêu đề, hạn và link vào email. Không đưa nội dung transcript (quyết định D06).

Migration của phần này là `0008`. Migration tiếp theo cần `down_revision = "0008"`.

## 5. Lỗi thường gặp
| Hiện tượng | Cách xử lý |
|---|---|
| `mail is off` | Chưa điền `SMTP_HOST`, hoặc điền nhầm vào dòng trùng ở dưới |
| `not sent: SMTPAuthenticationError` | Sai App Password, hoặc đang dùng mật khẩu Gmail thường |
| `token step: HTTP 400` | Refresh token sai hoặc hết hạn, lấy lại token |
| `token step: HTTP 401` | Sai Client ID hoặc Client secret |
| `space step: HTTP 403` | Chưa bật Google Meet REST API, sai scope, hoặc tài khoản không được phép |
| `401 invalid_client` trên trang Google | Dán sai Client ID trong Playground |
| `redirect_uri_mismatch` | Redirect URI trong Client không khớp |
| Tạo lịch được nhưng không có mail | Chưa khởi động lại app sau khi sửa `.env`, mail nằm trong Spam, hoặc tài khoản `@meetingone.test` |

## 6. Giới hạn hiện tại
- App phải đang chạy thì mail mới được gửi. App tắt đúng lúc cần nhắc thì mail gửi khi app chạy lại, miễn là cuộc họp chưa bắt đầu.
- Link Meet được tạo ở chế độ mở: ai có link đều vào phòng được, không phải chờ duyệt. Không đăng link ở nơi công khai.
- Chưa có: màn hình lịch họp, gắn bản ghi âm vào lịch họp, thông báo chuông, sự kiện Google Calendar.
- D20 trong `decisions.md` còn ghi app không tự gửi email và dùng Google Calendar. Cần Long cập nhật trước khi merge.
