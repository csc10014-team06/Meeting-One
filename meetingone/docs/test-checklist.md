# Manual test checklist

From the Scope table of the technical plan (15/11). Run it on the demo laptop before each rehearsal, on two browsers
(Chrome and Edge, or Safari on a Mac). Automated coverage is listed so nobody repeats it by hand without reason:
`pytest` (AI + backend), `npm test` (frontend units), `npm run e2e` (Playwright, the whole flow with the fake pipeline).

Mark each line: ✅ ok · ❌ bug (write the issue) · — not run.

## Accounts and profile (Figma 01, 11)
| # | Check | Expected | Auto |
|---|---|---|---|
| 1 | Sign up with name, display name, email, password, two nicknames | lands on "Mẫu giọng"; nicknames saved | e2e, pytest |
| 2 | Sign up again with the same email / same display name (other case) | "Email này đã có tài khoản" / "Tên hiển thị này đã có người dùng" | pytest |
| 3 | Password with 7 characters | refused | pytest |
| 4 | Sign in with a wrong password 5 times, then the right one | "Sai quá nhiều lần…" for about 10 minutes | pytest |
| 5 | Sign out, press Back | back on the sign-in page, no data shown | |
| 6 | Profile: change full name, display name, nicknames; change password | saved; new password works | pytest |

## Voice sample (Figma 01)
| # | Check | Expected | Auto |
|---|---|---|---|
| 7 | Record, stop before 20 s | "Mẫu quá ngắn", nothing uploaded | unit |
| 8 | Record 30 s, listen back, save without ticking consent | save disabled | |
| 9 | Record 30 s, tick consent, save | "Đã lưu mẫu giọng"; profile shows length + date | e2e (fake mic) |
| 10 | Block the microphone in the browser, press "Bắt đầu ghi" | "Trình duyệt chặn micro" + how to allow it | |
| 11 | Auto-stop | recording stops by itself at 45 s | unit |
| 12 | Profile → delete the sample | sample and file gone; participant picker shows "chưa có mẫu giọng" | pytest |

## New meeting, processing (Figma 03, 04)
| # | Check | Expected | Auto |
|---|---|---|---|
| 13 | Upload a .txt / .pdf | "Định dạng không hỗ trợ…" (browser) / 415 (server) | pytest |
| 14 | Upload a file over 200 MB | "File lớn hơn 200 MB." | pytest |
| 15 | Upload wav, mp3, m4a, webm each once | each processes | pytest (wav) |
| 16 | Upload bar | progress moves during the upload | |
| 17 | Processing page | steps advance; leaving and coming back keeps the state | e2e |
| 18 | Error + Retry (`FAKE_FAIL=llm` or network off) | "Xử lý thất bại" with the code; "Thử lại" finishes it | pytest, manual |
| 19 | Stop the server during processing, start it again | meeting shows failed "server restarted"; Retry works | pytest |
| 20 | A participant (not host) opens the processing page | sees the state, no Retry button | |

## Checkpoint 1: name speakers (Figma 05)
| # | Check | Expected | Auto |
|---|---|---|---|
| 21 | Speakers of people with samples | pre-filled, "khớp N%" shown | e2e, pytest |
| 22 | Play each speaker | plays that speaker's longest line, stops after it | |
| 23 | Pick a participant / "Người ngoài" with a name / clear | saved each time | pytest |
| 24 | Two participants called Nhật | always shown as N.Nhật / M.Nhật, never "Nhật" | pytest (AI) |
| 25 | Member opens the page | read-only, "Chỉ chủ trì gán tên người nói" | pytest |

## Meeting detail and evidence (Figma 06, 09)
| # | Check | Expected | Auto |
|---|---|---|---|
| 26 | Click an evidence chip | audio starts just before the sentence, stops just after; player bar shows speaker + quote | e2e, unit |
| 27 | "Xem trong bản ghi" | Transcript tab, the quote marked in yellow inside its line | unit |
| 28 | Click a transcript line; press Space outside a text field | plays from that line; Space pauses/resumes | |
| 29 | Seek far into a long (14 min) meeting | lands on the right second (AAC playback copy) | pytest (206) |
| 30 | Host edits a line used as evidence so the quote disappears | refused, lists the task | pytest, manual |
| 31 | Times | every time shown as mm:ss, deadlines "T2, 26/10" or "21:00 T3, 10/11" | unit |

## Checkpoint 2: review and confirm (Figma 16)
| # | Check | Expected | Auto |
|---|---|---|---|
| 32 | All new tasks | still draft until confirm; low confidence (< 60 %) only shows the "Độ tin cậy thấp" pill | pytest |
| 33 | Assign, change deadline, edit title, "Bỏ" (remove), "Giữ lại" (keep again) | each saved immediately | pytest, e2e |
| 34 | Add a task the AI missed without picking a line | Save disabled; with a line → "Thêm tay" | pytest |
| 35 | Confirm while a kept task has no owner | confirm bar and button blocked, dialog lists them (D13) | pytest, unit |
| 36 | "Xác nhận & giao N việc" | kept drafts become approved, meeting read-only, status pill "Đã xác nhận" | e2e, pytest |
| 37 | A stranger opens the meeting URL | not found (404) | pytest |

## My tasks and home (Figma 07, 02)
| # | Check | Expected | Auto |
|---|---|---|---|
| 38 | Member's "Việc của tôi" after confirm | only their approved tasks, sorted by deadline, overdue in red | pytest, e2e |
| 39 | Change status to "Đang làm" / "Xong", filter chips | counts update | pytest |
| 40 | Evidence from two different meetings | the player switches meeting and plays the right moment | |
| 41 | Home | my meetings with colored status, "Việc sắp đến hạn" with status pills, "Cuộc họp chờ xác nhận" count | |
| 42 | Phone width (DevTools 375 px) on 06 and 07 | no sideways scrolling, buttons reachable | manual (checked 16/11) |

## Privacy (plan: Security and privacy)
| # | Check | Expected | Auto |
|---|---|---|---|
| 43 | `git status` after a session | nothing under `var/`, no `.env`, no audio | |
| 44 | Open `/api/v1/me/voice-sample/audio` as another user | 404 | pytest |
| 45 | Sign-up page and new meeting | say where audio and voice are sent (DeepInfra, Gemini); new meeting needs recording consent | unit (consent) |
| 47 | Import voices: `python -m backend.import_voices data/audio/voices --dry-run` | every file shows a person or a reason it was skipped | pytest |
| 48 | Task manager: drag a card to Done, flag a task, host resolves it on Flags | columns move, host and member get a bell notification | e2e + pytest |
| 49 | Project: create, add a member, start a meeting from the project page | members filled in, progress counts the project's tasks | pytest |
| 46 | Language switch (Profile, sign-in page) | VI ↔ EN, every screen translated, choice kept after reload (D14) | |

## Shared link (D18, proposed)
Run through the shared HTTPS link from **3 laptops and 1 phone**, Chrome and Edge, with the host's `.env` set as in
`.env.example` ("Shared server"). Write each failure as a GitHub issue with device + browser.

| # | Check | Expected | Auto |
|---|---|---|---|
| 50 | Day 1: upload a 30 MB recording through the link, time it | under ~3 minutes; otherwise switch `SHARE_PROVIDER=cloudflare` and tell the team | |
| 51 | Record a voice sample on each device through the link | the browser asks for the microphone (HTTPS) and the sample saves | |
| 52 | Open the link signed out; try to sign up (also `POST /auth/signup` directly) | no sign-up link; the API answers 403 `signup_closed` | pytest |
| 53 | Host runs `python -m backend.admin add <email> <name>` for each member; each signs in with the one-time password and changes it on Profile | all 7 sign in; the people picker lists all teammates | pytest |
| 54 | Upload more than the per-person quota (e.g. a 4th meeting in 24 h) | Vietnamese message with the wait time; nothing left on the host's disk | pytest + unit |
| 55 | Upload a recording longer than `MAX_AUDIO_MIN` | "Bản ghi dài hơn … phút" | pytest + unit |
| 56 | Wrong password 5 times from a phone on mobile data, then the right one from a laptop on Wi-Fi | the laptop still signs in (the lock is per e-mail + IP) | pytest |
| 57 | Two members edit the review of the same meeting at once | both see the last saved values after reload; nothing is lost silently | |
| 58 | 30-minute meeting upload through the link | finishes; processing page keeps polling | |
| 59 | Host removes `SIGNUP_OPEN=false` from `.env` and runs `share` | `share` refuses to start and names `SIGNUP_OPEN=false` | |
| 60 | Host machine restarts, then `scripts\share.ps1` again | same `*.ts.net` link works; meetings and tasks are still there | |
| 61 | `python -m backend.admin users` / `usage` / `lock <email>` on the host | usage per person; a locked account is signed out and cannot sign in | pytest |
| 62 | `scripts\backup.ps1`, then restore the copy on another member's laptop (`--restore <copy> --to var`) | same meetings and tasks, audio plays | pytest |

## Trello export (D20 plan 2)
Once, with the team's real Trello workspace (`docs/trello-setup.md`) and the bot's keys in the host's `.env`.

| # | Check | Expected | Auto |
|---|---|---|---|
| 63 | Start the server | the log says `Trello export: REAL` | |
| 64 | Two members link their Trello account in the profile (or `PATCH /me`); one enters a wrong username | linked ones show their username; the wrong one gets "no Trello account has this username" | pytest (scripted) |
| 65 | Confirm the demo meeting `[Demo xử lý sẵn]`, attached to a project | the confirm answers at once; `export_state` goes `pending` -> `done`; a private board named after the project appears with Cần làm / Đang làm / Xong | pytest (fake) |
| 66 | Open the board as a linked project member, then as a member of another project | the first sees one card per approved task (name, members, due date in local time, description with quotes and link back; no card for removed tasks); the second does not see the board | |
| 67 | Click "Mở trong MeetingOne" on a card | the meeting opens on the tasks tab | |
| 68 | `python -m backend.services.export_trello <meeting_id>` twice | no new card (no duplicates) | pytest |
| 69 | Remove a member from the project; then add them back | they lose the board, then get it back; a person added to the board by hand stays | pytest (scripted) |
| 70 | As a member, flag an exported task; as host, fix it in Trello and resolve with a reply | the member gets the bell with the reply; the task in the app is unchanged | pytest |
| 71 | A board with many cards: confirm a meeting, Retry, look at the log | no duplicates, no 429 errors (checks the limits in `trello-setup.md`, "Not checked") | |
| 72 | Confirm a meeting before a member links; then that member links their Trello username | within a few seconds they are on the board and on the cards of their tasks; nothing else on the cards changed | pytest (scripted) |
