# MeetingOne – Báo cáo: server chung qua link HTTPS (D18)

Ngày 03/12/2026 · nhánh `truyen/shared-hosting` (cắt từ `main` `00720bc`)

Mục tiêu: một máy trong nhóm (máy host) chạy MeetingOne, **ai cũng mở được qua một link HTTPS và tự đăng ký**, thay vì
mỗi người một bản localhost. Dựa trên ý tưởng của "MeetingOne – Shared hosting plan" (W1–W7).

> **Cập nhật (Long duyệt hướng đi):** server chung **chỉ cho 7 tài khoản của nhóm, tắt đăng ký**
> (`SIGNUP_OPEN=false`, `share` không chạy nếu chưa tắt). Máy host tạo tài khoản bằng
> `python -m backend.admin add <email> <tên hiển thị>` (in mật khẩu dùng một lần). Danh bạ riêng tư và giới hạn đăng
> ký theo IP vẫn còn trong code nhưng để tắt. Các mục bên dưới nói "ai cũng đăng ký" là bản cũ.

**Trạng thái:** code, script, test và tài liệu đã xong. **Chưa deploy thật**: còn thiếu máy host, tài khoản Tailscale
và các bước làm tay ở mục 3.

## 1. Đã làm

### Commit trên nhánh
| Commit | Nội dung |
|---|---|
| `a570211` | D18 (**proposed**, chờ Long duyệt) trong `meetingone/docs/decisions.md`; `meetingone/CLAUDE.md` bỏ câu "mọi thứ chạy trên localhost" |
| `b18d271` | Backend + frontend: các lớp bảo vệ khi mở đăng ký cho mọi người, contract API |
| `d9787d5` | Script `share` (mở link) và `backup` (sao lưu / khôi phục) cho máy host |
| `b2f9997` | README mục "Server chung", demo runbook chạy trên link chung, checklist test mục 50–62 |

### Chọn tunnel (đã tra tài liệu)
| | Tailscale Funnel (**mặc định**) | Cloudflare quick tunnel (**dự phòng**) | Cloudflare named tunnel (không chọn) |
|---|---|---|---|
| Link | Cố định `https://<máy>.<tailnet>.ts.net` | Đổi mỗi lần chạy | Cố định, nhưng **phải mua domain** |
| Giới hạn upload | Không công bố | 100 MB (script đặt 95 MB) | 100 MB |
| Ai đọc được audio | TLS kết thúc trên máy host | Cloudflare giải mã | Cloudflare giải mã |
| Rủi ro | Đang beta, băng thông không công bố con số | "Chỉ để test", tối đa 200 request đồng thời | Tốn tiền domain |

### Bảo vệ khi ai cũng đăng ký được
Tất cả là setting trong `.env`, **mặc định tắt**, nên localhost vẫn chạy như cũ. Giá trị gợi ý cho máy host nằm trong
`meetingone/.env.example` (sau chữ `host:`).

| Vấn đề | Cách chặn | Setting |
|---|---|---|
| Cookie phiên đi qua HTTPS | Cờ Secure | `COOKIE_SECURE` |
| Người lạ xem được email của mọi người qua `GET /users` | Chỉ thấy người đã chung dự án/cuộc họp; người mới phải gõ **đúng email đầy đủ**. Đoán `user_id` để thêm người lạ bị từ chối như user không tồn tại | `PRIVATE_DIRECTORY` |
| Spam upload đốt tiền API | Quota 24 giờ: số cuộc họp và phút ghi âm theo người, tổng phút cả server, độ dài mỗi file. Cuộc họp đã xoá vẫn bị tính. Upload song song cũng không lọt (giữ chỗ trước khi lưu). Độ dài được đo bằng giải mã file, không tin header | `QUOTA_MEETINGS_PER_DAY`, `QUOTA_AUDIO_MIN_PER_DAY`, `DAILY_AUDIO_MIN_LIMIT`, `MAX_AUDIO_MIN` |
| Đầy ổ cứng máy host | Dung lượng tối đa mỗi người, chặn upload khi ổ gần đầy, mẫu giọng tối đa N giây | `USER_STORAGE_MB`, `MIN_FREE_DISK_GB`, `MAX_VOICE_SEC` |
| Bot tạo tài khoản, dò email | Giới hạn số lần đăng ký mỗi IP; mọi lần thử đều bị đếm, kể cả "email đã dùng" | `SIGNUP_PER_IP_PER_HOUR` |
| Người lạ cố tình nhập sai để khoá tài khoản người khác | Khoá theo (email + IP); thêm trần số lần sai mỗi IP | `LOGIN_IP_MAX_FAILURES` |
| Bị spam tài khoản | Công tắc tắt đăng ký (403, ẩn link đăng ký) | `SIGNUP_OPEN` |
| Không có công cụ quản lý | `python -m backend.admin users` / `usage` / `lock <email>` | |
| Mất dữ liệu | `python -m backend.backup`: SQLite online backup + `var/meetings` + `var/voice`, giữ 7 bản; khôi phục sửa lại đường dẫn file, dữ liệu cũ được **dời sang chỗ khác**, không xoá | `BACKUP_DIR`, `BACKUP_KEEP` |

Frontend: thông báo tiếng Việt/Anh cho quota, file quá dài, ổ đầy, đăng ký bị đóng; gợi ý "gõ đúng email" ở ô chọn
người (cuộc họp mới, tạo dự án, thêm thành viên); trang đăng ký ghi rõ dữ liệu lưu trên máy chủ của nhóm.

### Script cho máy host (`meetingone/scripts/`)
| Script | Làm gì |
|---|---|
| `share.ps1` / `share.sh` | Build frontend, chạy server `127.0.0.1:8000`, mở Funnel (hoặc `-Provider cloudflare`). **Từ chối chạy** nếu `.env` thiếu các mục bảo vệ. Không bao giờ chạy `backend.seed` |
| `backup.ps1` / `backup.sh` | Sao lưu, `--list`, `--restore <bản> --to <thư mục> [--force]` |
| `backup-schedule.ps1` | Đăng ký Task Scheduler chạy backup hằng ngày (chủ máy host tự chạy) |

### Sửa sau review bảo mật
Một agent review riêng tìm ra 4 lỗi, đã sửa cả 4 kèm test:
1. Upload song song cùng lúc lọt quota → giữ chỗ trước khi lưu (đã kiểm tra: bỏ phần giữ chỗ thì test fail).
2. Header file khai sai độ dài → đo bằng giải mã file.
3. Đăng ký với email có sẵn không bị đếm → dò email không giới hạn → mọi lần thử đều đếm.
4. Mẫu giọng không giới hạn độ dài → `MAX_VOICE_SEC` + kiểm tra ổ trống.

### Test đã chạy
| Lệnh | Kết quả |
|---|---|
| `python -m pytest -q` (trong `meetingone/`) | **126 passed** (trước: 106; thêm 20 test mới ở `test_shared_server.py`, `test_backup.py`) |
| `npm test` / `npm run typecheck` / `npm run build` | 30 passed / ok / ok |
| `npm run e2e` (Playwright, Edge) | 1 passed, cả với cấu hình mặc định lẫn khi bật toàn bộ bảo vệ |
| `ruff check` các file mới/sửa | sạch (còn lỗi cũ ở `ai/llm/eval_tasks.py`, `test_projects.py`, `test_schema.py`) |
| Đi qua app bằng trình duyệt (desktop + mobile 375 px), AI giả lập | đăng ký, upload, gán tên người nói, duyệt; danh bạ riêng tư; file quá dài bị chặn; vượt quota hiện thông báo tiếng Việt; file bị từ chối không còn trên đĩa; tắt đăng ký thì link ẩn và API trả 403; `admin lock`; backup rồi restore |

## 2. Thay đổi so với plan gốc
- Cloudflare named tunnel → **Tailscale Funnel** (named tunnel cần mua domain). Cloudflare quick tunnel giữ làm dự phòng.
- Plan gốc tạo 7 tài khoản bằng seed → **mọi người tự đăng ký** (app mở cho mọi người); thêm các lớp bảo vệ ở trên.
- W6 (test nhiều thiết bị) chỉ viết checklist; chạy được khi đã có link thật.

## 3. Còn thiếu để deploy
| # | Việc | Ai làm |
|---|---|---|
| 1 | **Long duyệt D18** (và PR của nhánh này; M.Nhật review backend + contract) | Long, M.Nhật |
| 2 | **Chọn máy host:** bật cả ngày, cắm sạc, tắt sleep, mạng ổn định | Nhóm |
| 3 | Trên máy host: clone repo, checkout nhánh này (hoặc `main` sau khi merge), chạy `meetingone\scripts\setup.ps1` | Chủ máy host |
| 4 | **Tạo tài khoản Tailscale** cho nhóm, `winget install tailscale.tailscale`, đăng nhập; trong admin console bật **MagicDNS** và **HTTPS Certificates**; trong app Windows bật **Run unattended** | Chủ máy host |
| 5 | Điền `meetingone\.env` phần "Shared server" theo `.env.example` (`COOKIE_SECURE=true`, `PRIVATE_DIRECTORY=true`, `ALLOWED_ORIGINS=<link ts.net>,http://127.0.0.1:8000,http://localhost:8000`, quota, giới hạn IP, `MIN_FREE_DISK_GB`, `MAX_VOICE_SEC`) | Chủ máy host |
| 6 | Muốn dùng AI thật: `PIPELINE=real`, `DEEPINFRA_API_KEY`, `LLM_API_KEY` với **Gemini bản trả phí** (bản miễn phí có thể dùng nội dung cuộc họp). Key chỉ nằm trong `.env` của máy host | Chủ máy host |
| 7 | Không để 7 tài khoản thử `@meetingone.test` (mật khẩu mặc định) trên link công khai: dùng `DATA_DIR` mới hoặc `python -m backend.admin lock <email>` | Chủ máy host |
| 8 | Chạy `meetingone\scripts\share.ps1`, lấy link; lần đầu DNS có thể mất tới 10 phút | Chủ máy host |
| 9 | Chạy `meetingone\scripts\backup-schedule.ps1` một lần để backup hằng ngày | Chủ máy host |
| 10 | **Ngày đầu:** upload file 30 MB qua link, đo thời gian. Quá ~3 phút thì dùng `share.ps1 -Provider cloudflare` | Chủ máy host |
| 11 | Chạy checklist mục 50–62 (`meetingone/docs/test-checklist.md`) từ 3 laptop + 1 điện thoại; lỗi ghi thành GitHub issue | Vy + nhóm |
| 12 | Thử khôi phục backup trên một máy khác (`backup.ps1 --restore <bản> --to var`) | Một thành viên |

## 4. Chưa kiểm tra được / rủi ro còn lại
- **Chưa test link thật:** Funnel/Cloudflare, cookie Secure qua HTTPS thật, tốc độ upload qua tunnel.
- **IP thật của người dùng:** giới hạn theo IP cần tunnel gửi `X-Forwarded-For`. Nếu Funnel không gửi, mọi người bị coi là cùng một IP (giới hạn đăng ký thành chung cả server). Phải kiểm tra trên máy host bằng hai thiết bị khác mạng.
- Cờ `--allowed-mail` của cloudflared (tuỳ chọn) chưa thử được; nếu sai, script dừng an toàn.
- Lỗi có sẵn từ trước, nay người lạ cũng chạm tới được (chưa sửa trong đợt này):
  - nút "Thử lại" gọi lại AI thật mà không bị tính quota;
  - người đã biết email của ai đó có thể thêm họ vào dự án/cuộc họp mà không cần họ đồng ý;
  - tra cứu bằng email đầy đủ không giới hạn số lần.
- Sổ ghi cuộc họp đã xoá và "đã tra email" nằm trong bộ nhớ, mất khi khởi động lại server.
- Funnel đang beta và không công bố giới hạn băng thông.
- Máy host tắt/sleep/mất mạng là link sập với mọi người; dự phòng là `scripts/demo` trên laptop thuyết trình (xem `meetingone/docs/demo-runbook.md`).

## 5. Chạy thử trên máy mình (không cần tunnel)
Trong `meetingone/`, đặt các biến bảo vệ (ví dụ `PIPELINE=fake`, `PRIVATE_DIRECTORY=true`, `QUOTA_MEETINGS_PER_DAY=2`,
`MAX_AUDIO_MIN=5`) rồi chạy `.\.venv\Scripts\python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000` sau khi đã
`npm --prefix frontend run build`. Các bước thử: `meetingone/docs/test-checklist.md` mục 52–55, 59, 61–62.
