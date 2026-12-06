# MeetingOne

Ứng dụng biến **file ghi âm cuộc họp** thành **transcript, biên bản và danh sách việc cho từng người**
(mỗi việc có bằng chứng: câu nói gốc). Người duyệt (thư ký) luôn phải kiểm tra trước khi xác nhận.
Đồ án CS252. Chạy trên localhost khi phát triển; một server chung có link HTTPS cho mọi người (D18, mục "Server chung" bên dưới).

```
upload audio -> ASR + diarization -> transcript.json -> LLM -> tasks.json -> người duyệt -> xác nhận
```

## Cấu trúc thư mục
| Thư mục | Nội dung |
|---|---|
| `backend/` | API + database |
| `frontend/` | Giao diện |
| `ai/speech/` | ASR + diarization, benchmark |
| `ai/llm/` | Prompt, trích task, đánh giá |
| `data/samples/` | JSON mẫu đã thống nhất |
| `data/scripts/` | Kịch bản họp + đáp án (Vy) |
| `data/audio/` | File ghi âm thật, **không đưa lên Git** |
| `docs/` | Quyết định, schema JSON |
| `prototype/` | Bản demo giao diện v2 (mở bằng trình duyệt) |

## Bắt đầu
```bash
git clone <link-repo>
cd meetingone
cp .env.example .env      # điền API key thật vào .env, KHÔNG commit file này
git checkout -b ten-ban/viec-dang-lam
```

## Chạy ứng dụng (localhost)
Cần: Python 3.11, Node 20+ (npm). Không cần cài ffmpeg (backend dùng bản kèm theo `imageio-ffmpeg`).

**Windows (PowerShell)**, từ thư mục gốc repo:
```powershell
powershell -ExecutionPolicy Bypass -File meetingone\scripts\setup.ps1   # một lần: venv, pip, npm ci, .env, dữ liệu demo
powershell -ExecutionPolicy Bypass -File meetingone\scripts\demo.ps1    # build giao diện + 1 server: http://127.0.0.1:8000
```
**macOS / Linux:** `bash meetingone/scripts/setup.sh` rồi `bash meetingone/scripts/demo.sh`.

Khi phát triển: `scripts/dev.ps1` (hoặc `dev.sh`) chạy backend có reload ở :8000 và Vite ở :3000 → mở http://localhost:3000.

- `PIPELINE=auto` (mặc định trong `.env`): dùng AI thật (DeepInfra + Gemini) khi đã điền **cả** `DEEPINFRA_API_KEY` và `LLM_API_KEY`; thiếu key thì dùng AI giả lập và app hiện dải cảnh báo "Chế độ thử". Log lúc khởi động ghi rõ đang dùng chế độ nào.
- `PIPELINE=fake`: luôn dùng AI giả lập từ `data/samples` (mọi file đều cho **cùng một** kết quả mẫu), không cần key, không tốn phí. Dùng làm phương án dự phòng **có ghi rõ** khi demo (D07). `PIPELINE=real`: luôn gọi API thật.
- `PIPELINE=real`: điền `DEEPINFRA_API_KEY`, `LLM_API_KEY` trong `.env`. Muốn tự gán tên người nói theo mẫu giọng: `pip install -e ".[voice]"` (torch, nặng); không cài thì chủ trì gán tên ở bước 1.
- Dữ liệu demo (`python -m backend.seed`): 7 tài khoản `long@`, `nnhat@`, `truyen@`, `mnhat@`, `han@`, `dieu@`, `vy@meetingone.test`, mật khẩu thử mặc định ghi trong `backend/seed.py` (`--password` để đổi), và một cuộc họp **xử lý sẵn** có nhãn "[Demo xử lý sẵn]".
- `FAKE_FAIL=llm` (hoặc `speech`): AI giả lập lỗi một lần để demo nút Thử lại.
- Dữ liệu (database, file họp, mẫu giọng) nằm trong `var/` (không đưa lên Git).

- Demo: thứ tự và kịch bản trong `docs/demo-runbook.md`; danh sách kiểm thử tay `docs/test-checklist.md`; thời gian + chi phí từng bước AI: `python -m backend.runs`.

Kiểm thử: `.venv\Scripts\python -m pytest -q` (AI + backend, không gọi API thật) và trong `frontend/`: `npm run typecheck`, `npm test`, `npm run build`, `npm run e2e` (Playwright với Edge đã cài, toàn bộ luồng với AI giả lập).

## Server chung (link HTTPS, D18)
Một máy trong nhóm (máy host) chạy MeetingOne và mở cho **7 thành viên** qua một link HTTPS bằng **Cloudflare Tunnel**
(mặc định). Có hai kiểu:
- **Named tunnel** (link cố định, ví dụ `https://meetingone.<domain-của-nhóm>`): cần một domain đã thêm vào tài khoản
  Cloudflare của nhóm. Điền `CLOUDFLARE_TUNNEL_TOKEN` và `SHARE_URL` trong `.env`.
- **Quick tunnel** (không cần tài khoản): để trống token, link `https://*.trycloudflare.com` **đổi mỗi lần chạy**.

Tailscale Funnel (`-Provider funnel`) vẫn dùng được nếu nhóm muốn link cố định mà không có domain.
**Đăng ký bị tắt** (`SIGNUP_OPEN=false`): máy host tạo sẵn 7 tài khoản, mỗi người mở link, đăng nhập bằng mật khẩu
một lần rồi đổi mật khẩu ở trang Hồ sơ. Không cài gì. Dữ liệu (database, file họp, mẫu giọng) chỉ nằm trên máy host.

**Cài một lần trên máy host**
1. Máy luôn bật, cắm sạc, tắt sleep, mạng ổn định. Chạy `scripts\setup.ps1` như phần trên.
2. Cài cloudflared: `winget install Cloudflare.cloudflared`. Muốn link cố định (named tunnel):
   1. Trong dashboard Cloudflare: **Zero Trust → Networks → Tunnels → Create a tunnel** (kiểu *Cloudflared*), đặt tên
      `meetingone`, copy **token** (chuỗi dài sau `--token` trong lệnh cài, **không** cần chạy lệnh cài service đó).
   2. Tab **Public Hostname** của tunnel: chọn domain, subdomain ví dụ `meetingone`, Service `HTTP` → `127.0.0.1:8000`.
   3. Trong `meetingone\.env`: `CLOUDFLARE_TUNNEL_TOKEN=<token>` và `SHARE_URL=https://meetingone.<domain>`.
      Token là bí mật: chỉ nằm trong `.env` của máy host, không commit, không gửi lên nhóm chat.
   (Dùng Tailscale thay thế: `winget install tailscale.tailscale`, bật **MagicDNS**, **HTTPS Certificates**,
   **Run unattended**, đặt `SHARE_PROVIDER=funnel` và `ALLOWED_ORIGINS=<link ts.net>,http://127.0.0.1:8000,http://localhost:8000`.)
3. Trong `meetingone\.env` điền phần "Shared server" theo `.env.example` (các giá trị gợi ý ghi sau chữ `host:`):
   `COOKIE_SECURE=true`, `SIGNUP_OPEN=false`, `LOGIN_IP_MAX_FAILURES`, quota và `MIN_FREE_DISK_GB`. Dùng AI thật thì thêm `PIPELINE=real`, `DEEPINFRA_API_KEY`,
   `LLM_API_KEY` (**Gemini bản trả phí**: bản miễn phí có thể dùng nội dung cuộc họp). Key chỉ nằm trong `.env` này.
4. Dùng `DATA_DIR` mới (không chạy `backend.seed` trên máy host: nó tạo 7 tài khoản thử `@meetingone.test`). Tạo 7
   tài khoản thật, mỗi lệnh in ra một mật khẩu dùng một lần, gửi riêng cho từng người:
   `python -m backend.admin add <email> Long` (tương tự `N.Nhật`, `Truyền`, `M.Nhật`, `Hân`, `Diệu`, `Vy`; họ tên và
   biệt danh lấy từ danh sách nhóm trong `backend/seed.py`).
5. Lên lịch backup hằng ngày (chỉ chủ máy chạy): `powershell -ExecutionPolicy Bypass -File meetingone\scripts\backup-schedule.ps1`.

**Bật / tắt**
```powershell
powershell -ExecutionPolicy Bypass -File meetingone\scripts\share.ps1                    # build + server + Cloudflare, in ra link
powershell -ExecutionPolicy Bypass -File meetingone\scripts\share.ps1 -Provider funnel  # thay bằng Tailscale Funnel
```
Tắt: `Ctrl+C` trong cửa sổ đó (tunnel tắt theo). macOS/Linux: `bash meetingone/scripts/share.sh [funnel]`.
Script **từ chối chạy** nếu `.env` thiếu các mục bảo vệ hoặc chưa tắt đăng ký, và không bao giờ chạy `backend.seed`.
- Qua Cloudflare, file tải lên tối đa 95 MB (Cloudflare chặn trên 100 MB) → file lớn hơn thì đổi sang m4a trước bằng
  `scripts/convert-audio.sh`. Cloudflare giải mã HTTPS ở giữa đường, nên về lý thuyết đọc được audio đi qua.
- **Chạy local không cần host:** không chạy `share`, để trống phần "Shared server" trong `.env` (mặc định đều tắt) và
  dùng `scripts\dev.ps1` như cũ. Code host không đổi gì khi chạy localhost.
- Không ai tự đăng ký được (API trả 403, trang đăng nhập ẩn link đăng ký). Cần thêm người: `python -m backend.admin add`.
- Quota (24 giờ gần nhất, tính cả cuộc họp đã xoá): mặc định gợi ý 3 cuộc họp + 60 phút ghi âm mỗi người, 300 phút
  cho cả server, mỗi file tối đa 90 phút, 1 GB mỗi người, mẫu giọng tối đa 120 giây. Upload song song cũng không vượt
  được quota.

**Quản lý (trên máy host, trong `meetingone/`, venv đang bật)**
| Việc | Lệnh |
|---|---|
| Tạo tài khoản (in mật khẩu dùng một lần) | `python -m backend.admin add <email> <tên hiển thị>` |
| Xem tài khoản + mức dùng 24 giờ | `python -m backend.admin users` · `python -m backend.admin usage` |
| Khoá tài khoản phá hoại (đăng xuất mọi nơi, đổi mật khẩu ngẫu nhiên) | `python -m backend.admin lock <email>` |
| Backup ngay / xem các bản | `scripts\backup.ps1` · `scripts\backup.ps1 --list` (giữ 7 bản trong `meetingone\backups\`) |
| Khôi phục (tắt server trước) | `scripts\backup.ps1 --restore <bản> --to var --force` (dữ liệu cũ được **dời sang** `var.before-restore-…`, không bị xoá) |

Server sập (link không mở được): báo người giữ máy host; người đó xem log `%TEMP%\meetingone-cloudflared.log` (hoặc
`tailscale funnel status` nếu dùng Funnel) rồi chạy lại `scripts\share.ps1`. Hướng dẫn demo trên link chung: `docs/demo-runbook.md`.

## Quy tắc chung
- Làm trên **branch riêng**, tạo Pull Request, không đẩy thẳng lên `main`.
- **Không commit** `.env`, API key, hoặc audio có giọng thật của nhóm.
- Thời gian trong JSON luôn là **mili giây**.
- AI chỉ tạo **bản nháp**; `confidence` chỉ để tham khảo.
- Chi tiết: `CLAUDE.md` và `docs/decisions.md`.
