# MeetingOne

Ứng dụng biến **file ghi âm cuộc họp** thành **transcript, biên bản và danh sách việc cho từng người**
(mỗi việc có bằng chứng: câu nói gốc). Người duyệt (thư ký) luôn phải kiểm tra trước khi xác nhận.
Đồ án CS252, chạy trên localhost.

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

## Quy tắc chung
- Làm trên **branch riêng**, tạo Pull Request, không đẩy thẳng lên `main`.
- **Không commit** `.env`, API key, hoặc audio có giọng thật của nhóm.
- Thời gian trong JSON luôn là **mili giây**.
- AI chỉ tạo **bản nháp**; `confidence` chỉ để tham khảo.
- Chi tiết: `CLAUDE.md` và `docs/decisions.md`.
