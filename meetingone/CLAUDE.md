# MeetingOne — project context for Claude Code

Read this first. It is the shared context for everyone on the team, so keep it short and true.
Course project CS252, team of 7. Development runs on **localhost**; one shared host publishes the app over HTTPS
(Tailscale Funnel) for the 7 team accounts only, sign-up closed (D18, proposed). Team language is Vietnamese
(English technical terms mixed in); reply in simple Vietnamese when the user writes Vietnamese.

## What the app does
Input: a meeting **audio file** that a user uploads.
Output: transcript, meeting summary (biên bản) and a **task list per person, each task with evidence**
(the transcript segment + quote it came from). A human (the secretary/host) must review and confirm.

Pipeline: `upload audio -> ASR + diarization (speech API) -> transcript JSON -> LLM -> tasks JSON -> human review -> confirm`

## Rules the team already decided (do not break them)
1. **AI only creates drafts.** Every new task starts as `Draft`. A person reviews, edits and approves.
2. **`confidence` is for display only.** Never use it to auto-approve, auto-assign or send anything.
3. **Time is in milliseconds** in all JSON (`start_ms`, `end_ms`). The frontend converts to seconds only when playing audio.
4. **Segment IDs are stable** (`seg_0001`...). Editing text must not change a segment_id. If a segment is split, update the evidence or re-run extraction. A task must never point to a segment that no longer exists.
5. **Evidence is mandatory:** every task has at least one `{segment_id, quote}`.
6. **Never guess.** Unknown deadline -> `null` (keep the original words in `deadline_text`). A deadline is a local
   date **and time** `YYYY-MM-DDTHH:MM` (tasks format 2.0.0); if only the day is said, the time is `23:59` (D10). Unknown assignee -> do not assign someone at random; show "Chưa xác định người nói / người phụ trách" and let the reviewer fix it. In JSON an unknown assignee is `{"speaker_id": null, "display_name": null}`; in the database `assignee_user_id` is NULL (`docs/decisions.md` P02).
7. **Negation and changed decisions matter.** "Không giao Long..." must not become a task for Long. If the group changes the owner or deadline later in the meeting, the **final** decision wins.
8. **Secrets and audio never go to Git.** API keys live in `.env` (only `.env.example` is committed). Real voice recordings stay out of the repo (see `data/audio/README.md`).
9. **Work on your own branch**, open a PR; do not push straight to `main`.

## Data formats
Authoritative schemas: `docs/schemas/transcript.schema.json` (format 1.0.0) and `docs/schemas/tasks.schema.json` (format 2.0.0: deadline with time of day).
Examples: `data/samples/meetingone_demo_001.transcript.json` and `.tasks.json`.
Samples 001-003 all follow the agreed shape. `data/samples/legacy/tasks_result_002.json` / `_003.json` are
the old LLM test outputs (`task`, `assignee` as a string, `source_segment_ids`); they were converted to
`meetingone_demo_002/003.tasks.json` and are kept only for history. The LLM must output the agreed shape
(`ai/llm/README.md`). `confidence` may be `null` when the model gives no score; `summary` (minutes text) is optional.

## Folders
- `backend/`  API + database (localhost, or the shared host behind the tunnel, D18) (upload audio, call ASR/LLM, store transcript/tasks, review/confirm endpoints)
- `frontend/` UI: upload, transcript view with evidence + audio play, task review (Draft -> edit -> approve)
- `ai/pipeline.py` the AI pipeline the backend imports (audio -> transcript -> summary + tasks), see `docs/ai-pipeline.md`
- `ai/speech/` ASR + diarization experiments, benchmark and report
- `ai/llm/` prompts, task-extraction tests, evaluation against ground truth
- `data/samples/` agreed JSON examples; `data/scripts/` the two scripted test meetings + ground truth (xlsx); `data/audio/` private recordings (git-ignored)
- `docs/` decisions, schemas, specs; `prototype/` v2 click-through HTML prototype (reference for UI, not production code)
- `scripts/` helper scripts

## Roles (who to ask)
| Person | Role |
|---|---|
| Long | PM + backend support, repo, demo order |
| N.Nhật (nhat_npm) | AI speech: ASR + diarization, benchmark |
| Truyền (truyen_lp) | AI LLM: prompt, task extraction, JSON |
| M.Nhật (nhat_dm) | Backend: API, database, timestamp merge |
| Hân (han_htg) | Frontend |
| Diệu (dieu_sp) | UI/UX (Figma) |
| Vy (vy_th) | QA + data: scripts, ground truth transcripts |

Two people are called "Nhật": always write N.Nhật vs M.Nhật, never just "Nhật" in code, data or tasks.

## Audio
Keep the original recording untouched. For the speech API use a working copy:
`ffmpeg -i in.m4a -ac 1 -ar 16000 -c:a pcm_s16le out.wav` (script: `scripts/convert-audio.sh`).
App upload accepts wav, mp3, m4a, webm (limit 200 MB).

## In scope since D11 (technical plan 15/11)
Accounts (email + password), voice samples recorded in the browser (consent required) to pre-name speakers,
host review in two checkpoints (name speakers, confirm tasks), a personal "My tasks" page.
Since D19: search across meetings and "Ask the meeting" (answers cite checked transcript lines, never guess).
Since D20 (meeting-first): planned meetings with a Google Meet link and e-mails sent by the app (D21: invitation, changes, cancellation, 1-hour reminder; no Google Calendar); confirmed tasks are exported
once to Notion and become read-only here; members flag exported tasks, the host fixes them in Notion.

## Out of scope for the MVP (do later)
Real-time transcription, bots or extensions that join Google Meet, e-mail from the app other than the planned-meeting e-mails of D21. (Projects, flags and in-app notifications moved into scope with D15, 16/11; the in-app task
board was replaced by the Notion export in D20.)

## Links
- Figma: https://www.figma.com/design/ZiIV98qzBmq3PadP64COnm/Untitled?node-id=0-1
- Task tracker: the team's Google Sheet "Computational Thinking - Meeting App" (tabs per week)
