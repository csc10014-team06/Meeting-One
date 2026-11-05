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

## Quy tắc chung
- Làm trên **branch riêng**, tạo Pull Request, không đẩy thẳng lên `main`.
- **Không commit** `.env`, API key, hoặc audio có giọng thật của nhóm.
- Thời gian trong JSON luôn là **mili giây**.
- AI chỉ tạo **bản nháp**; `confidence` chỉ để tham khảo.
- Chi tiết: `CLAUDE.md` và `docs/decisions.md`.
