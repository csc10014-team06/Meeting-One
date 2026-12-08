# Decisions and open issues

Source: Meeting 01 (27/10) and Meeting 02 (02/11) scripts + ground truth (`data/scripts/`), and team discussion.

## Decided
| ID | Decision |
|---|---|
| D01 | MVP first: upload audio, transcript, speaker separation, minutes, tasks. Voice registration and real-time come later. |
| D02 | AI creates drafts only; a human reviews and confirms. Confidence is only for reference, never auto-approves or sends anything. |
| D03 | API/JSON use milliseconds; the frontend converts to seconds when playing audio. |
| D04 | Backend owns timestamp merge (ASR segments + diarization). Hân helps test the UI after the API is correct. |
| D05 | Use the current ASR/diarization option for integration; the official API is chosen after the benchmark report. |
| D06 | Real audio never goes to public GitHub; keep it in a private place. API keys only in `.env`. |
| D07 | The demo runs the real flow on a short audio. Pre-computed results must be clearly labelled as such. A real error case is used to show the human review step. |
| D08 | Capturing audio directly from Google Meet (extension, bot, captions) is out of scope for the MVP. The input is an uploaded file. |
| D09 | Keep the original recording; use a 16 kHz mono WAV working copy for the speech API. |
| D10 | Task deadlines include the time of day: `deadline` is local `YYYY-MM-DDTHH:MM` (tasks format_version 2.0.0, top-level `timezone`, default Asia/Ho_Chi_Minh). If the meeting names a day but no time, the time is **23:59**. No day known -> `null`. `deadline_text` always keeps the original words, so the reviewer can see whether the time was said or defaulted. (Long, 15/11) |

| D11 | Accounts (email + password), voice samples and a personal "My tasks" page are **in scope** (technical plan 15/11). This replaces the "voice registration is out of scope" line of D01 and `CLAUDE.md`. Voice samples need explicit consent (`consent_at`) and are only used to name speakers. |
| D12 | The backend stores and serves; `ai.pipeline` does the timestamp merge (diarization turns -> ASR per turn). This corrects D04. |
| D13 | Review screen follows the v2 prototype: the host **removes** wrong AI tasks (status `rejected`, can be kept again), fixes assignee and deadline, adds missed tasks, then confirms once. That confirm (`POST /meetings/{id}/confirm` with `approve_drafts: true`) approves every kept draft; it is still refused while a kept task has no assignee. Rule 1 holds: a person (the host) reviews and approves every task, and `confidence` is only shown ("Low confidence" below 0.6). Without the flag the old per-task approve flow still works. (15/11) |
| D15 | Projects, the task manager (To do / In progress / Done / Flagged), flags resolved by the host and in-app notifications from the v2 prototype are **in scope** (asked by the team on 16/11; tell Long). Voice samples may be bulk-imported from files named after the person (`backend.import_voices`); a voice the model does not recognise stays unnamed, and the host still confirms names with one click (checkpoint 1 kept). No e-mail or push. (16/11) |
| D14 | The UI has Vietnamese (default, demo language) and English, switched in the sidebar or on the sign-in page (kept in the browser). All strings live in `frontend/src/strings.vi.ts` and `strings.en.ts`. (15/11) |
| D16 | Guests: name-only assignees, no account and no access; meetings can be attached/detached from projects by the host. The host may add up to 20 guests per meeting (at upload or before confirm). A guest can name a speaker and be a task assignee, so tasks of people without an account can still be confirmed; guests never get a login, "My tasks", notifications or flags. Guest names are unique in the meeting (case-insensitive, also against participants' names and nicknames), so N.Nhật vs M.Nhật stay apart. The host can attach a meeting to an active project they are a member of, or detach it, also after confirm (attaching only if the host owns the project or its owner took part in the meeting); participants are not added to the project automatically. P02 is unchanged: no assignee = no user and no guest. (04/12) |
| D17 | One task can have **several assignees** (participant accounts and/or guests, at most 30). Each assignee has their own work status (To do / In progress / Done) and their own progress note; the task counts as done only when **all** assignees are done, guests included. Guests cannot sign in (D16), so the host sets a guest's status (and note) after confirm. The "Mọi người" button in the task editor adds all participants and guests of the meeting at once; people can then be removed one by one (it is not a dynamic label). Flags are per person: each assignee can flag the task, and resolving a flag changes only the flagger's part (except "remove", which rejects the whole task). The AI output is unchanged: 0 or 1 assignee per task, `tasks.schema.json` stays 2.0.0. P02 is unchanged: no assignee = an empty list. (05/12) |
| D18 | **PROPOSED (Truyền, 03/12; renumbered from D16 when merged with dev, which already had D16/D17), waiting for Long.** One shared server for everyone: a host machine runs `scripts/share` and publishes `127.0.0.1:8000` over HTTPS with **Cloudflare Tunnel** (M.Nhật, 06/12: changed from Tailscale Funnel): a named tunnel with a fixed link on the team's domain (`CLOUDFLARE_TUNNEL_TOKEN` + `SHARE_URL`), or a quick tunnel with no account (link changes on each start). Cloudflare caps uploads at 100 MB (the server uses 95 MB) and decrypts the traffic in the middle; Tailscale Funnel (`*.ts.net`, TLS ends on the host) stays as an option. **Only the 7 team accounts** use it (Long, 03/12): sign-up is closed (`SIGNUP_OPEN=false`, `scripts/share` refuses to start otherwise) and the host creates the accounts with `python -m backend.admin add`, each with a random one-time password the person changes on the Profile page. The link is still public, so the shared server also turns on: Secure cookies, per-person daily quotas (meetings, audio minutes, storage), a server-wide daily audio cap, a free-disk check, a sign-in limit per IP, and `python -m backend.admin` to lock an account. The private user directory and the per-IP sign-up limit stay in the code but are off (only needed if sign-up ever reopens). SQLite and `var/` stay on the host with a daily backup (`scripts/backup`); Postgres and cloud storage stay out of scope. Gemini must use a paid tier on the shared server (D06: the free tier may use the content). Localhost (`scripts/dev`, `scripts/demo`) keeps working for development and as the demo fallback. |
| D19 | (Renumbered from D17 when merged with dev, which already had D16/D17.) Search across meetings and Ask the meeting are in scope for the next round. Search: SQLite FTS5 over segment text (diacritics ignored), only meetings the user hosts or takes part in. Ask: one meeting at a time, the whole transcript goes to Gemini, every citation is checked by the server (segment of this meeting, exact quote); no valid citation -> "not found", never a guess. Answers are not stored and never create or change tasks. Contract: `docs/openapi.yaml` v0.3. |
| P01 | RESOLVED: DeepInfra Nemotron Diarization + Nemotron Transcribe is the official speech API. |
| P02 | RESOLVED: unknown assignee = `assignee_user_id = NULL` in the database; the API keeps returning `{"speaker_id": null, "display_name": null}`. |
| P04 | RESOLVED: the summary lives in `meetings.summary` and is served by `GET /meetings/{id}/summary` (still exported as the optional `summary` of the tasks JSON). |

## Open (not decided yet)
| ID | Issue |
|---|---|
| P03 | Date of the rehearsal before the demo (decide after the 06/11 integration test). |

## Known test cases to cover
- ASR drops "không" in a negative sentence -> LLM creates a wrong task (Meeting 02, SEG_007).
- Diarization merges two voices (7 people -> 6 speakers).
- ASR segment overlaps two speakers (timestamp merge picks the wrong speaker).
- Owner or deadline changed later in the meeting -> use the final decision.
- A suggestion that was never accepted must not become a task ("hay giao Hân làm không?").

## Later (after the MVP)
v2 prototype ideas in `prototype/meetingone-v2.html`: projects that group meetings, a task-manager tab,
members flagging tasks for the host, two checkpoints only (speaker approval, host confirm).
Voice identification, and automatic capture from Google Meet (bot or captions), are future work.
