# Demo runbook (D07)

Order agreed in D07: **the real flow on a short recording, one planned error case, then a pre-processed meeting
that is labelled as such.** The demo runs on the **shared link** (D16, `scripts/share.ps1` on the host machine);
the fallback is the presenting laptop on localhost (`scripts/demo.ps1`, below), which needs nothing deployed.

## Shared link (D16)

The morning of the demo, on the host machine:
1. Host on, plugged in, sleep off; `scripts\share.ps1` running; the `*.ts.net` link opens on a phone.
2. Fresh backup: `scripts\backup.ps1` (check with `scripts\backup.ps1 --list`).
3. `python -m backend.admin usage`: the presenters' quota is not used up by rehearsals (quotas count the last 24 h,
   deleted meetings included). If needed, raise `QUOTA_*` in the host's `.env` for the day and restart `share`.
4. Presenter signed in through the link, microphone allowed for the link's address.
5. One short test meeting processed with `PIPELINE=real` (keys and the paid Gemini tier in the host's `.env` only).
6. Fallback laptop has `scripts/demo` built and tested (the steps below), with the seeded demo meeting.

## The day before

1. From a clean clone, follow `README.md` → "Chạy ứng dụng" (`scripts/setup.ps1`, then `scripts/demo.ps1`).
2. In `.env`: `PIPELINE=real`, `DEEPINFRA_API_KEY`, `LLM_API_KEY` (paid Gemini tier for any non-scripted meeting:
   on the free tier Google may use the content), optional `DEEPINFRA_PRICE_PER_MIN` so the cost shows in the report.
   For pre-named speakers with real voices: `pip install -e ".[voice]"` (large download, model fetched on first use).
3. Sign up the presenters in the app and record their voice samples (about 30 s each, quiet room, the laptop's mic).
4. Do one full rehearsal with the short recording below and check timing with `python -m backend.runs`.
5. Keep a copy of `var/` from a good rehearsal: if the network fails on the day, restore it and use part C.

## Recordings

| Use | File | Length | Why |
|---|---|---|---|
| A. Real flow | a 2–3 minute cut of `Kịch bản 3` (private, `data/audio/`, never in Git) | short | finishes in about a minute with the real APIs |
| B. Error case | any recording, with `FAKE_FAIL=llm` and `PIPELINE=fake` on a second terminal, or unplug the network before checkpoint 1 with `PIPELINE=real` | — | shows the error card and Retry (raw answers re-used, no new speech cost) |
| C. Pre-processed | `python -m backend.seed` → "[Demo xử lý sẵn] Họp nhóm 29/10" | 3.4 min | labelled "Dữ liệu xử lý sẵn (demo)" everywhere it appears |

## Script (about 10 minutes)

**A. Real flow (host: Long)**
1. "Cuộc họp mới": title, add the participants (they show "có mẫu giọng"), drop the recording, tick the recording consent, "Tạo & bắt đầu xử lý".
2. Processing page: point at the steps (tách người nói → chuyển giọng nói → gán tên). It stops at checkpoint 1.
3. "Gán tên người nói": speakers are pre-filled from voice samples with a match score (display only, rule 2).
   Play one speaker, correct one name if needed, "Xác nhận và tạo danh sách việc".
4. Meeting page: "Biên bản" (minutes), "Danh sách việc" (drafts, rule 1), click an evidence chip → the audio plays from
   that moment and stops after the sentence; "Xem trong bản ghi" shows the exact quote marked in the transcript.
5. "Duyệt & xác nhận": point at the summary, play one evidence chip, remove ("Bỏ") one wrong task, show that the
   confirm bar stays blocked while a kept task has no assignee, assign it, then "Xác nhận & giao N việc" (D13).
6. Sign in as a member (second browser profile): "Việc của tôi" lists their tasks with the evidence; change one to
   "Đang làm".

**B. Error case**
7. Upload with the error switch on, confirm speakers → "Xử lý thất bại · llm_failed" → "Thử lại" → done.

**C. Pre-processed meeting**
8. Open "[Demo xử lý sẵn] …": say it was processed before the demo (the label is on the page), walk through
   review quickly if A was short on time.

**Close:** `python -m backend.runs` shows seconds per step, audio sent to the ASR, estimated cost and LLM tokens.

## If something goes wrong

| Symptom | Do |
|---|---|
| Gemini 503 / 429 | "Thử lại" on the processing page (fallback models: `LLM_FALLBACK_MODELS`); otherwise switch to C |
| DeepInfra slow | keep talking over the processing page; it polls every 2.5 s; or switch to C |
| Server closed during processing | restart `scripts/demo.ps1`: the meeting shows "server restarted" with "Thử lại" |
| Microphone blocked when recording a sample | lock icon in the address bar → allow the microphone for 127.0.0.1, "Thử lại" |
| Wrong speaker names | fix them on "Gán tên người nói" (before confirming) — that is the point of checkpoint 1 |
| Shared link does not open | on the host: `tailscale status` (signed in?), `tailscale funnel status`; restart `scripts\share.ps1`; first start can take 10 min for DNS. Still down → fallback laptop (`scripts/demo`) |
| Funnel too slow for the upload | `scripts\share.ps1 -Provider cloudflare` (new link each start, uploads ≤ 95 MB: convert to m4a with `scripts/convert-audio.sh`) |
| "413" or a Cloudflare error page on upload | Cloudflare mode refuses files over 100 MB: convert to m4a first |
| "Bạn đã tạo … cuộc họp" / "… phút ghi âm" | quota reached: use another presenter's account, or raise `QUOTA_*` on the host and restart `share` |
