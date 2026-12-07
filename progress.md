# MeetingOne – Progress report

Plan: *MeetingOne – Technical plan (backend, database, frontend)*, 15 Nov 2026. Executor prompts: [`prompts/EXECUTOR_PROMPTS.md`](prompts/EXECUTOR_PROMPTS.md).
Integration branch: **`mnhat/demo-integration`** (cut from `main`; every task branch was cut from it and merged back with `--no-ff` once its checks passed). Nothing has been pushed.

## Status

| # | Branch | Phase | Status | Checks at merge |
|---|---|---|---|---|
| T01 | `mnhat/task-plan` | 1 Foundations | Done | `var/` ignored; draft DB schema merged from `origin/long/ai-pipeline` |
| T02 | `mnhat/api-contract` | 1 Foundations | Done | `openapi.yaml` parses (24 paths) |
| T03 | `mnhat/ai-participants` | 1 Foundations | Done | `pytest ai`: 52 passed (45 old + 7 new) |
| T04 | `mnhat/backend-foundation` | 1 Foundations | Done | `pytest backend`: 24 passed; uvicorn starts, `/health` 200 |
| T05 | `mnhat/frontend-foundation` | 1 Foundations | Done | typecheck, 4 tests, build; sign-up checked in the browser |
| T06 | `mnhat/backend-core-flow` | 2 Core flow | Done | `pytest backend`: 33 passed (Range 206, retry, restart recovery) |
| T07 | `mnhat/frontend-core-flow` | 2 Core flow | Done | typecheck, 11 tests, build; upload → speakers → playback checked in the browser |
| T08 | `mnhat/backend-review` | 3 Review + My tasks | Done | `pytest backend`: 39 passed incl. contract test |
| T09 | `mnhat/frontend-review` | 3 Review + My tasks | Done | typecheck, 13 tests, build; review → confirm → My tasks checked in the browser |
| T10 | `mnhat/integration-ci` | 4 Harden | Done | `pytest backend`: 41 passed; single-server demo smoke test |
| T11 | `mnhat/e2e-hardening` | 4 Harden | Done | definition-of-done test, real-adapter test; error + Retry checked in the browser |
| T12 | `mnhat/progress-report` | Report | Done | this file |
| T13 | `mnhat/transcript-polish` | 4 Harden | Done | 16 frontend tests (first Testing Library test); quote highlight, text edit, delete checked in the browser |
| T14 | `mnhat/mobile-layout` | 4 Harden | Done | screens 06 and 07 at 375 px: no sideways scroll, task body full width |
| T15 | `mnhat/playwright-e2e` | 4 Harden | Done | `npm run e2e`: 1 passed (Edge, fake microphone) |
| T16 | `mnhat/demo-runbook` | 4 Harden | Done | `pytest`: 97 passed incl. the runs report |
| T17 | `mnhat/progress-phase4` | Report | Done | this update |
| T18 | `mnhat/plan-gaps` | 4 Harden | Done | `pytest`: 97 passed; typecheck, 23 frontend tests, build; `npm run e2e`: 1 passed |
| T19 | `mnhat/v2-ui` | 4 Harden | Done | `pytest`: 98 passed; typecheck, 24 frontend tests, build; `npm run e2e`: 1 passed; 12 screens compared with the v2 prototype in VI and EN, 375 px checked |
| T21 | `contract/search-ask` | 5 Search + Ask | Done | contract PR: `pytest`: 103 passed (6 stub tests); typecheck, 18 frontend tests, build |
| T22 | `han/search` | 5 Search + Ask | Done | `pytest`: 108 passed (8 search + migration tests); typecheck, 21 frontend tests, build |
| T23 | `codex/ask` | 5 Search + Ask | In review | `pytest -q`: 111 passed; fake-mode Ask smoke test returned a verified citation; live evaluation needs an LLM key |
| T24 | `codex/ask-frontend` | 5 Ask | In review | Q&A panel and citation playback added; user reports browser check works; frontend automation remains to run |

Final state of `mnhat/demo-integration`: **97 Python tests pass** (52 AI package + 45 backend), frontend typecheck clean, **16 frontend tests pass**, production build succeeds, and the **Playwright end-to-end flow passes** in Edge. With T18 (branch `mnhat/plan-gaps`, not merged yet): 97 Python tests, **23 frontend tests**, build and the Playwright flow pass. The clean-clone check in the last section was run after T12 (96 / 13 tests at that point).

## What each branch changed

**T01 `mnhat/task-plan`.** Decisions D11 (accounts, voice samples, My tasks in scope), D12 (backend stores and serves, `ai.pipeline` merges timestamps) and P01/P02/P04 resolved in `docs/decisions.md`. Scope lines updated in `CLAUDE.md`. `var/` added to `.gitignore`. The draft DB (`backend/db/schema.sql`, `store.py`, 9 tests) merged from `origin/long/ai-pipeline`. Executor prompts added.
Files: `meetingone/docs/decisions.md`, `meetingone/CLAUDE.md`, `meetingone/.gitignore`, `meetingone/backend/db/*`, `prompts/EXECUTOR_PROMPTS.md`.

**T02 `mnhat/api-contract`.** OpenAPI 0.2.0 covering cookie auth, `/me`, `/users`, voice samples, participants, `awaiting_speakers`, both checkpoints, manual tasks, segment edit, retry, delete, Range audio and `/me/tasks`. New error codes: `unauthenticated`, `forbidden`, `conflict`, `rate_limited`.
Files: `meetingone/docs/openapi.yaml`, `meetingone/docs/api-contract.md`.

**T03 `mnhat/ai-participants`.** `transcribe_meeting`, `extract_tasks` and `process_meeting` accept `participants=[{display_name, aliases, sample_paths}]`, which replaces the hard-coded `ROSTER` and the voice-sample folder (`None` keeps the old behaviour). A name that fits two participants (a bare "Nhật") stays unassigned. Speaker naming is skipped when the `[voice]` extra is missing. ffmpeg is found via `FFMPEG_BINARY`, then `PATH`, then `imageio-ffmpeg`.
Files: `meetingone/ai/pipeline.py`, `ai/llm/{prompt,extract,pipeline}.py`, `ai/speech/{audio,members,pipeline}.py`, `ai/tests/test_participants.py`.

**T04 `mnhat/backend-foundation`.** FastAPI app factory with a lifespan (migrate, purge expired sessions). Settings come from `.env`. SQLAlchemy 2 models. Alembic `0001` runs the draft `schema.sql`; `0002` adds users, nicknames, sessions, voice samples and participants, rebuilds `meetings` with the new columns and `awaiting_speakers`, links speakers and tasks to users, and extends the rename trigger. Error bodies follow the contract. Security: Origin check, Argon2id, HttpOnly SameSite=Lax session cookie storing only the SHA-256 of the token, and a sign-in rate limit. Includes `/auth/*`, `/me`, `/users`, and the fake/real pipeline adapters.
Files: `meetingone/backend/{app,settings}.py`, `backend/db/{models,session}.py`, `backend/db/migrations/**`, `backend/api/{auth,users,deps,errors,serialize}.py`, `backend/services/{security,pipeline_adapter}.py`, `backend/schemas/auth.py`, `backend/tests/*`, `pyproject.toml` (extra `backend`), `.env.example`.

**T05 `mnhat/frontend-foundation`.** Vite + React + TypeScript on port 3000, proxying `/api` to 8000. Tailwind is mapped to the prototype tokens and the prototype's component CSS is ported. Fonts come from `@fontsource`, so they work offline. UI kit (`ui/`), app shell, router with an auth guard, TanStack Query, `ApiError` client with XHR upload progress, types generated from the OpenAPI file, `strings.vi.ts`, MSW mocks (`VITE_MOCK=1`), and the sign-in and sign-up pages.
Files: `meetingone/frontend/**` (config, `src/api`, `src/app`, `src/ui`, `src/styles`, `src/features/auth`, `src/mocks`, `src/lib`).

**T06 `mnhat/backend-core-flow`.** Voice samples: consent required, converted to 16 kHz WAV, under 20 s rejected, a new sample replaces the old file, only the owner can listen. Upload with participants: streamed, with 415/413/422 checks. One-thread job runner: playback copy (AAC m4a), speech phase until `awaiting_speakers`, then the LLM phase after checkpoint 1. Progress writes are throttled; failures record `failed_stage`; Retry re-uses raw API responses; restart recovery marks interrupted meetings failed. Endpoints: speakers (name by account or free text), status, transcript, Range audio, and the permission matrix (stranger gets 404, participant gets 403 on host actions).
Files: `meetingone/backend/api/{voice,meetings,transcript}.py`, `backend/services/{jobs,storage}.py`, `backend/db/repo.py`, tests.

**T07 `mnhat/frontend-core-flow`.** Voice recorder (`MediaRecorder`, live bars, auto-stop at 45 s, "too short" under 20 s, consent). New meeting page (participant picker, upload progress). Processing page (2.5 s polling, error and Retry). Name speakers page (voice-matched suggestions with score). One shared `<audio>` player that starts 300 ms early and stops at `end_ms` + 300 ms, with Space to toggle. Player bar, evidence chips, Transcript tab with click-to-play, recent meetings in the sidebar.
Files: `meetingone/frontend/src/{player,features/auth,features/meetings,api/meetings.ts}`.

**T08 `mnhat/backend-review`.** Task list and edit (host only, before confirm). Manual tasks with evidence quoted exactly. Segment text edit, refused when a quote would stop matching. Summary endpoint. Confirm returns 409 with the draft and unassigned tasks; on success approved tasks get `work_status = todo` and the meeting becomes read-only. Delete removes rows and files. `/me/tasks` with a status filter. Contract test against `openapi.yaml`.
Files: `meetingone/backend/api/{tasks,my_tasks}.py`, `backend/tests/{test_review,test_contract}.py`. This branch also removed a Vite cache folder that T07 had committed by mistake.

**T09 `mnhat/frontend-review`.** Summary and Tasks tabs. Review page with assign, deadline, approve/reject/undo, an edit dialog, an add-missed-task dialog with a transcript line picker, and a confirm dialog listing the blockers. My tasks list with status filter and evidence playback across meetings. Home and Profile pages.
Files: `meetingone/frontend/src/features/{review,tasks,profile}/**`, `features/meetings/{HomePage,DetailTabs,TaskCard}.tsx`, `src/api/tasks.ts`.

**T10 `mnhat/integration-ci`.** FastAPI serves `frontend/dist`, with deep links falling back to the app, so one server runs the demo. `backend.seed` creates seven demo accounts and one labelled pre-processed meeting (D07). Setup, dev and demo scripts for PowerShell and bash. GitHub Actions CI. README run instructions.
Files: `meetingone/backend/{app,seed}.py`, `meetingone/scripts/*`, `.github/workflows/ci.yml`, READMEs.

**T11 `mnhat/e2e-hardening`.** An end-to-end test of the plan's definition of done, and a `PIPELINE=real` test that runs the real `ai.pipeline` through the backend with only the HTTP calls faked. `.gitattributes` keeps LF line endings in shell scripts.
Files: `meetingone/backend/tests/{test_e2e_flow,test_real_adapter}.py`, `.gitattributes`, `meetingone/frontend/README.md`.

**T13 `mnhat/transcript-polish`.** The quote of the evidence being played is marked inside its transcript line; "Xem trong bản ghi" on every task plays the clip and opens that line. The host can correct a transcript line before confirm (refused, with the task ids, when an evidence quote would break). Delete meeting button with a confirm dialog. First Testing Library component test.
Files: `meetingone/frontend/src/features/meetings/{TranscriptView,TaskCard,DetailTabs,MeetingPage}.tsx`, `src/api/meetings.ts`, `src/strings.vi.ts`, `TranscriptView.test.tsx`.

**T14 `mnhat/mobile-layout`.** The prototype's mobile rules already stack the shell; on phones the My tasks row now gives the task its full width (status select below), evidence chips span the card, and cards, transcript lines and the player are tighter. Checked at 375 px on the meeting tabs, My tasks and home.
Files: `meetingone/frontend/src/styles/index.css`.

**T15 `mnhat/playwright-e2e`.** `npm run e2e` builds the UI, starts the real backend with the fake pipeline on a fresh data dir and drives the installed Edge: sign-up and a real recording through `MediaRecorder` with Chromium's fake microphone, upload with a participant, pre-named speakers, review and confirm, My tasks for both people, and an evidence click that moves `audio.currentTime`.
Files: `meetingone/frontend/{playwright.config.ts,e2e/*}`, `package.json`, `vite.config.ts`.

**T16 `mnhat/demo-runbook`.** `docs/demo-runbook.md` (D07 order, day-before checklist, 10-minute script, fallbacks), `docs/test-checklist.md` (45 manual checks from the Scope table, each with its automated coverage), `python -m backend.runs` (seconds per AI step, audio sent to the ASR, estimated cost, LLM tokens and errors, from `pipeline_runs`).
Files: `meetingone/backend/{runs.py,tests/test_runs.py}`, `meetingone/docs/{demo-runbook,test-checklist}.md`, `meetingone/README.md`.

**T18 `mnhat/plan-gaps`.** A check of the plan against the code (15 Nov) found the backend, database, API and pages complete, and three gaps in the frontend stack and docs:
- *Radix select* (plan, Frontend stack: "Radix UI primitives for dialog, select, tabs"). The six native `<select>` elements (speaker naming, review assignee, edit/add task assignee, My tasks status) now use `ui/Select.tsx` on `@radix-ui/react-select`, styled like the prototype (dashed "unset" and orange "warn" states kept). The trigger exposes `data-value`; Space-to-play ignores the open list.
- *React Hook Form + Zod* (plan: "Sign-up, new meeting, task edit"). The new meeting form, the task edit dialog and the add-task dialog now validate with Zod schemas that use the backend's limits: title 1–300 characters, deadline `YYYY-MM-DDTHH:MM` (D10), 1–5 evidence lines (rule 5), a supported audio file under 200 MB, a meeting date. Errors appear under each field.
- *Stale notes*: `.env.example` said the speech provider was not chosen (P01 is resolved: DeepInfra), and `CLAUDE.md` rule 6 said P02 was open.
Tests: `Select.test.tsx` (empty label, pick, back to empty) and `taskForms.test.ts` (the three schemas); the Playwright flow now drives the Radix selects.
Files: `meetingone/frontend/src/ui/{Select.tsx,Select.test.tsx,index.ts}`, `src/features/review/{TaskDialogs.tsx,ReviewPage.tsx,taskForms.test.ts}`, `src/features/meetings/{NewMeetingPage,SpeakersPage}.tsx`, `src/features/tasks/MyTasksPage.tsx`, `src/player/PlayerProvider.tsx`, `src/styles/index.css`, `src/strings.vi.ts`, `src/test/setup.ts`, `e2e/meeting-flow.spec.ts`, `package.json`, `meetingone/.env.example`, `meetingone/CLAUDE.md`.

**T19 `mnhat/v2-ui`.** Code review of everything built so far, the v2 look on the 12 in-scope screens, and English.
- *Review fixes.* (1) Status pills, "Hoàn tác"/"Xóa" buttons and other styles were missing in the build: the prototype CSS sat inside Tailwind's `@layer components`, and Tailwind removes classes it cannot see in the source (`p-${tone}`, `btn-${variant}`). The prototype CSS is now plain CSS. (2) The "unknown speaker" label overflowed the speaker card. (3) Changing the password now signs out the user's other browsers. (4) The same person had two avatar colors in the transcript. (5) Profile and voice pages no longer request a voice sample that does not exist (404 in the console). The rest of the backend (auth, permissions, uploads, jobs, Range audio, repo, confirm rules) was read and needed no change.
- *v2 look* (`prototype/meetingone-v2.html`; projects, flags, Kanban and the bell stay out as the plan says): home with dated greeting, tinted day boxes, colored status pills and task status pills; meeting header "date · host · length · status" with participants on the right; tabs Summary, Transcript, Tasks; Key points card; tasks as a table; processing with step states, current-step card and the error under the steps; speakers with the "Who spoke when" timeline; review with the summary card, the "Tasks found by AI" table (Edit, Remove/Keep, Low confidence) and a sticky "Confirm & send N tasks" bar; My tasks as v2's List table; new meeting with numbered sections and recording consent; profile with the identity in the card, voice sample on file with Play, and confirm-new-password; logo dot, My tasks count badge, player bar always shown with -10s/+10s.
- *Confirm approves kept drafts (D13).* `POST /meetings/{id}/confirm` takes `{"approve_drafts": true}`: every task the host kept is approved by that confirm; it is still refused while a kept task has no assignee. Without the flag the old flow is unchanged. Contract and types updated.
- *English (D14).* `strings.en.ts` (same shape as `strings.vi.ts`, checked by TypeScript), `i18n.ts`, a VI/EN switch in the sidebar and on the sign-in pages; dates follow the language.
Files: `meetingone/backend/api/{tasks,auth}.py`, tests; `docs/{openapi.yaml,decisions.md,demo-runbook.md,test-checklist.md}`; `meetingone/frontend/src/**` (pages, `i18n.ts`, `strings.en.ts`, `ui/LangSwitch.tsx`, `styles/*.css`), `e2e/meeting-flow.spec.ts`.

**T20 `mnhat/voice-import` → `mnhat/projects-db` → `mnhat/projects-api` → `mnhat/v2-parity` (16/11, D15).** Automatic speaker naming, projects, task manager, flags, notifications, and every screen checked against the v2 HTML.
- *Speaker naming (ECAPA + Hungarian, the speech harness's model).* It was already merged; it named nobody because no account had a voice sample. `python -m backend.import_voices <folder>` imports clips named `long_01.mp3`, `nnhat_01.mp3`… (person read from the file name, several clips of one person joined, unknown or ambiguous names such as a bare `nhat` skipped and listed, never guessed). `POST /meetings/{id}/speakers/rematch` matches the voices again on the stored audio (no paid API call; the host's own choices stay). The speakers page shows "N of M voices recognised", who has no sample, and "Match voices again"; confirming stays one click (checkpoint 1 of D11 kept).
- *Projects (v2 12–13).* Migration 0003: `projects`, `project_members`, `meetings.project_id` (old meetings go into "General"). Projects list (Active/Archived, cards with progress), project page (Overview: progress, by member, meeting summaries, meetings; Meetings; Tasks with person/status filters; Members, owner adds/removes), New/settings modal with archive. New meeting starts with "1 · Project" and takes the project's members.
- *Task manager (v2 14), replaces My tasks.* Board and List, columns To do / In progress / Done / Flagged, project chips, drag and drop, progress note, flag form (reason, note, suggested person); "Flagged" is an open row in `task_flags`, so withdrawing gives the task its own status back.
- *Flags to resolve (v2 17)* for the meeting host or project owner: keep (with reply), edit, reassign, remove; resolved history.
- *Bell.* `notifications` table, events for speakers/review waiting, tasks assigned, task done, flag sent/resolved, reassigned, added to a project; text in VI/EN; polled every 30 s.
- *Fixed frame.* The left column and the audio bar no longer move when the page scrolls; only the PROJECTS list scrolls inside the column.
- *v2 parity check.* Playwright screenshots of the prototype and the app side by side (desktop 1440 and phone 390) for Home, Projects, Project (3 tabs), Task manager (board, list), Flags, bell, New meeting, meeting, Profile; differences fixed (sidebar items and role line, avatars, project card, card status menu, New meeting sections). Kept on purpose: real data, the VI/EN switch (now on Profile and the sign-in pages), the "test mode" banner, no Google Meet / keywords / start time (out of scope), and the project summary is built from confirmed minutes (no AI "overall summary" call).
- *Team voice samples (16/11).* The 7 samples from the team's Drive folder (`long_th.wav`, `nhat_npm.wav`, `nhat_dm.wav`, `truyen_lp.wav`, `han_htg.wav`, `dieu_sp.wav`, `vy_th.wav`, ~30 s each) live in `meetingone/data/audio/voices/` (git-ignored); the importer understands the team handles. Checked offline on the Kịch bản 3 recording: the model named 7/7 voices like the host did (cosine 0.78–0.95).
Tests: backend `test_projects.py`, `test_voice_import.py`, migration tests (105 pytest pass); frontend `TaskManager.test.tsx` (28 vitest pass); Playwright flow now ends with a flag sent by Vy and kept by the host (pass).

## Install and run the demo locally

Requirements: Python 3.11 and Node 20+ with npm. ffmpeg does not need to be installed (the `imageio-ffmpeg` package ships one).

**Windows (PowerShell)**, from the repository root:
```powershell
powershell -ExecutionPolicy Bypass -File meetingone\scripts\setup.ps1   # once: venv, pip install, npm ci, .env, demo data
powershell -ExecutionPolicy Bypass -File meetingone\scripts\demo.ps1    # builds the UI, serves everything on http://127.0.0.1:8000
```
**macOS / Linux:**
```bash
bash meetingone/scripts/setup.sh
bash meetingone/scripts/demo.sh
```
For development (hot reload): `meetingone/scripts/dev.ps1` or `dev.sh`, then open http://localhost:3000.

Manual equivalent (from `meetingone/`):
```bash
py -3.11 -m venv .venv                                  # macOS/Linux: python3.11 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,backend]" # macOS/Linux: .venv/bin/python
copy .env.example .env                                  # PIPELINE=fake: no API keys needed
.venv\Scripts\python -m backend.seed                    # demo accounts + labelled demo meeting
npm --prefix frontend ci
npm --prefix frontend run build
.venv\Scripts\python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

- **Demo accounts:** `long@`, `nnhat@`, `truyen@`, `mnhat@`, `han@`, `dieu@`, `vy@meetingone.test`. The default test password is in `meetingone/backend/seed.py`; change it with `python -m backend.seed --password ...`.
- **`PIPELINE=fake`** (default) replays `data/samples`: no keys and no cost. It is the labelled fallback for the demo (D07). **`PIPELINE=real`** calls DeepInfra and Gemini; set `DEEPINFRA_API_KEY` and `LLM_API_KEY` in `.env`. Pre-naming speakers from voice samples with the real pipeline also needs `pip install -e ".[voice]"` (torch, a large download); without it the host names every speaker at checkpoint 1.
- **`FAKE_FAIL=llm`** (or `speech`) makes the fake pipeline fail once, to demo the error and Retry path.
- All data (database, meeting audio, voice samples) lives in `meetingone/var/`, which is git-ignored.

Tests: `.venv\Scripts\python -m pytest -q` from `meetingone/`; in `meetingone/frontend/`: `npm run typecheck`, `npm test`, `npm run build`.

## Verification

- Automated: 96 Python tests (AI package, migrations, auth, voice samples, upload validation, two-phase jobs, permissions, Range audio, retry, restart recovery, review/confirm rules, My tasks, contract, SPA serving, seed, definition of done, real adapter) and 13 frontend unit tests (`msToSeconds`, 23:59 deadline display, player reducer, quote highlight, recorder states, confirm blockers).
- By hand in the browser (fake pipeline): sign-up redirect to the voice step; upload with a participant; processing to checkpoint 1; speakers pre-named from voice samples with scores; speaker playback started 300 ms before `start_ms` and paused at `end_ms` + 300 ms; naming an unknown speaker; checkpoint 1; transcript click-to-play; host review (assign, reject, approve, add a missed task); confirm; My tasks with evidence playback and status change; Home; Profile; error + Retry with `FAKE_FAIL=llm`.
- Clean clone of `mnhat/demo-integration`: see the last section.

## Deviations from the plan, and what is left

- **No `agents/` folder exists** in the repository, so the workflow (plan, branch, implement, verify, commit, merge) is written at the top of `prompts/EXECUTOR_PROMPTS.md`.
- **Branching:** each task branch was cut from `mnhat/demo-integration`, not from `main`, because tasks depend on each other. `main` is unchanged.
- **Python 3.11** for the backend venv (the plan allows it when 3.9 is not suitable; the AI package still runs on 3.9).
- **Styling:** the prototype's component CSS is used through Tailwind's `@layer components` rather than rewritten as utility classes, so screens match the Figma capture exactly.
- **Playwright** runs locally with the installed Edge (`channel: msedge`, no browser download) and is not in CI yet, as the plan says (Playwright stays local until it is stable).
- **Not verified here:** recording with a physical microphone (the Playwright test records through Chromium's fake microphone, so `getUserMedia` → `MediaRecorder` → upload → ffmpeg is exercised, but not a real voice); a run with real DeepInfra/Gemini keys (`PIPELINE=real` is tested with only the HTTP calls faked); speaker-matching quality and `SPEAKER_THRESHOLD` tuning (needs real voices and the `[voice]` extra); LLM eval numbers on `Kịch bản 3` (needs a key).
- **Not possible on this machine (T19):** the Python 3.9 install check (only 3.11 and 3.14 are installed) and any run with real keys (there is no `.env` with DeepInfra/Gemini keys).
- **Checked against the plan on 15 Nov (T18):** nothing else in the plan's Scope, API, Database, Evidence playback, Frontend, Security or Testing sections is missing in code. What remains is only the "Not verified here" list above and the team tasks below.
- **Team tasks the executor cannot do:** marking the final Figma frames and renaming Figma blocks (the shared design file is the designer's), checking the ground truth, recording `Kịch bản 1`/`2`, the weekly real run with keys, and the rehearsal on the demo laptop (follow `docs/demo-runbook.md` and `docs/test-checklist.md`).

## Clean-clone check (final)

`git clone --branch mnhat/demo-integration` into an empty folder, then a new Python 3.11 venv and `pip install -e ".[dev,backend]"`:

| Step | Result |
|---|---|
| `python -m pytest -q` | 96 passed |
| `npm ci` | 353 packages installed |
| `npm run typecheck` | 0 errors |
| `npm test` | 13 passed |
| `npm run build` | built |
