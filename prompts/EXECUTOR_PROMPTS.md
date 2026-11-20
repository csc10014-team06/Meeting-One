# MeetingOne – Executor prompts

Source: *MeetingOne – Technical plan (backend, database, frontend)*, 15 Nov 2026.
Executor: Claude Opus 5.5. One prompt per task, in dependency order. People's names in the plan are ignored:
every task is done by the executor on a branch `mnhat/<task-slug>`.

## Agent workflow (applies to every task)

No `agents/` folder exists in the repository, so this is the workflow every task follows:

1. **Plan.** Read the files listed in `<files_to_modify>` and the plan section named in `<objective>`.
2. **Branch.** `git checkout mnhat/demo-integration && git checkout -b mnhat/<task-slug>`.
   (Tasks build on each other, so every task branch starts from the integration branch, which started from `main`.)
3. **Implement.** Only the scope of the task. Keep the team rules in `meetingone/CLAUDE.md` (ms times, stable
   segment ids, evidence mandatory, AI drafts only, no secrets/audio in Git).
4. **Verify.** Run every command in `<acceptance_criteria>`. A task is not done while one fails.
5. **Commit.** Small commits with clear messages, ending with the attribution line.
6. **Merge.** `git checkout mnhat/demo-integration && git merge --no-ff mnhat/<task-slug>`, then re-run the
   backend and frontend checks on the integration branch. Nothing is pushed.

Shared environment:
- Python 3.11 venv at `meetingone/.venv` (`py -3.11 -m venv meetingone/.venv`), install `pip install -e ".[dev,backend]"`.
- Node 24 + npm in `meetingone/frontend`.
- ffmpeg is not installed on the demo laptop: use `imageio-ffmpeg`'s binary (env `FFMPEG_BINARY` wins).
- `PIPELINE=fake` runs the whole app without API keys.

---

## Phase 1 – Foundations

### T01 `mnhat/task-plan` – Decisions, DB draft, ignore rules

<objective>
Record the decisions the plan needs (D11, D12, P01, P02, P04), update the scope line in `CLAUDE.md`, bring the
draft DB schema from `origin/long/ai-pipeline` onto this branch, and git-ignore `var/`. Add this prompt file.
</objective>
<files_to_modify>
meetingone/docs/decisions.md, meetingone/CLAUDE.md, meetingone/.gitignore,
meetingone/backend/db/{schema.sql,store.py,README.md,tests/} (from origin/long/ai-pipeline), prompts/EXECUTOR_PROMPTS.md
</files_to_modify>
<acceptance_criteria>
- `git log` shows the two DB draft commits merged; `meetingone/backend/db/schema.sql` exists.
- decisions.md has D11, D12 and P01/P02/P04 marked resolved; CLAUDE.md no longer lists voice registration as out of scope.
- `git check-ignore meetingone/var/x` prints the path.
</acceptance_criteria>
<constraints>Docs only plus the cherry-picked draft; no code changes.</constraints>

### T02 `mnhat/api-contract` – OpenAPI contract v0.2

<objective>
Update `docs/openapi.yaml` (and `api-contract.md`) with every new endpoint and change from the plan's *API* section:
auth, `/me`, `/users`, voice sample, participants on `POST /meetings`, `awaiting_speakers`, speakers confirm,
tasks add/confirm, retry, delete, audio, segment edit, `/me/tasks`. Cookie auth scheme, new error codes
`unauthenticated`, `forbidden`, `conflict`.
</objective>
<files_to_modify>meetingone/docs/openapi.yaml, meetingone/docs/api-contract.md</files_to_modify>
<acceptance_criteria>
- The YAML parses (`python -c "import yaml;yaml.safe_load(open('docs/openapi.yaml'))"`).
- Every path in the plan's *New endpoints* table appears.
</acceptance_criteria>
<constraints>Keep existing paths and the `$ref`s to `schemas/` unchanged; base URL stays `/api/v1`.</constraints>

### T03 `mnhat/ai-participants` – `participants` argument in the AI package

<objective>
`transcribe_meeting`, `extract_tasks`, `process_meeting` accept `participants: list[{display_name, aliases,
sample_paths}]`. It replaces the hard-coded `ROSTER` (prompt + canonical names) and the voice-sample folder
convention. Omitted -> current roster and `voice_samples` folder (CLI and existing tests unchanged). Bare "Nhật"
still matches nobody when two participants share it. ffmpeg path comes from `FFMPEG_BINARY` or `imageio-ffmpeg`.
</objective>
<files_to_modify>
meetingone/ai/pipeline.py, ai/llm/{prompt.py,extract.py,pipeline.py}, ai/speech/{members.py,pipeline.py,audio.py},
ai/tests/test_participants.py
</files_to_modify>
<acceptance_criteria>
- `python -m pytest ai -q` passes (all old tests + new participant tests).
- New tests: prompt lists the given participants and their aliases; `canonical_name` resolves aliases from
  participants; ambiguous alias shared by two people resolves to None; `participants=None` keeps ROSTER.
</acceptance_criteria>
<constraints>No network calls in tests. Do not change JSON output formats.</constraints>

### T04 `mnhat/backend-foundation` – FastAPI, DB, auth

<objective>
Backend skeleton per the plan's *Backend stack* and *Database design*: `backend/app.py` (`create_app`, lifespan),
`settings.py`, SQLAlchemy 2 models, Alembic `0001` (draft `schema.sql` as raw SQL) and `0002` (users, nicknames,
sessions, voice_samples, meeting_participants, new columns, `awaiting_speakers`, extended rename trigger), error
handling with the contract's error body, auth (`/auth/signup|login|logout`), `/me` GET/PATCH, `/users?q=`,
Argon2id, session cookie (HttpOnly, SameSite=Lax, 14 days, SHA-256 stored), Origin check, login rate limit,
`pipeline_adapter.py` with a fake adapter.
</objective>
<files_to_modify>
meetingone/pyproject.toml (extra `backend`), meetingone/backend/** (app.py, settings.py, db/, api/, services/,
schemas/, tests/), meetingone/alembic.ini, .env.example
</files_to_modify>
<acceptance_criteria>
- `python -m pytest backend -q` passes: migrations up from empty, auth flow, duplicate email -> 409, bad login
  -> same 401 for unknown email and wrong password, 401 without cookie, rate limit after 5 failures, extended trigger.
- `uvicorn backend.app:app --port 8000` starts and `GET /api/v1/health` returns 200.
</acceptance_criteria>
<constraints>Sync SQLAlchemy. Never log or return a password. Bind 127.0.0.1.</constraints>

### T05 `mnhat/frontend-foundation` – Vite app, tokens, UI kit, auth pages

<objective>
`meetingone/frontend`: Vite + React + TypeScript, Tailwind with the prototype's `:root` tokens, `@fontsource`
fonts (Be Vietnam Pro, Literata, JetBrains Mono), `ui/` components (Button, Input, Field, Card, Chip, Avatar,
Modal, Tabs, Toast, Empty, DuePill, Wave), app shell with sidebar, React Router with auth guard, TanStack Query,
`api/client.ts` (ApiError), types generated from `docs/openapi.yaml`, `strings.vi.ts`, MSW mocks from
`data/samples`, Login and Signup pages. Vite on port 3000 proxying `/api` to 8000.
</objective>
<files_to_modify>meetingone/frontend/** </files_to_modify>
<acceptance_criteria>
- `npm run typecheck`, `npm test`, `npm run build` pass.
- `npm run dev` serves `/login` and `/signup`; signing up against the real backend lands on `/`.
</acceptance_criteria>
<constraints>Do not copy the prototype's JavaScript; only its CSS and markup structure. All strings in strings.vi.ts.</constraints>

## Phase 2 – Core flow

### T06 `mnhat/backend-core-flow` – Voice samples, meetings, jobs, speakers, audio

<objective>
Voice sample endpoints (consent, 16 kHz mono WAV, <20 s -> 422, owner-only audio); `POST /meetings` with
`participant_ids` (caller = host), storage under `DATA_DIR/meetings/<id>/`, playback copy (AAC m4a, WAV fallback);
single-thread job worker with throttled progress, failure -> `failed` + error, `retry` with `reuse_raw`, restart
recovery; `GET /meetings`, `/meetings/{id}`, `/status`, `/transcript`, `/speakers`, `PUT /speakers/{id}`
(`{user_id}` or `{display_name}`), `POST /speakers/confirm` (starts extraction), `GET /audio` with Range;
permissions (stranger 404, participant 403 on host actions). Real pipeline adapter (participants, voice samples,
two phases) behind `PIPELINE=real`.
</objective>
<files_to_modify>meetingone/backend/{api,services,db,schemas,tests}/**</files_to_modify>
<acceptance_criteria>
- `python -m pytest backend -q` passes, including: upload validation (415, 413), two-phase job with the fake
  adapter reaching `awaiting_speakers` then `done`, permission matrix, audio `206` with `Content-Range`, failed job
  + retry, restart recovery marks stale jobs failed.
</acceptance_criteria>
<constraints>The client file name is never used as a path. `var/` is never served statically.</constraints>

### T07 `mnhat/frontend-core-flow` – Recorder, upload, processing, speakers, player

<objective>
Voice sample page (`useRecorder`: getUserMedia, MediaRecorder, timer, AnalyserNode bars, auto-stop 45 s, <20 s
"too short", listen back, upload with consent); New meeting (participant picker, XHR upload progress, client
checks); Processing page (poll 2.5 s, error + Retry); Name speakers page (pre-filled names, per-speaker play);
`PlayerProvider`/`usePlayer`/`PlayerBar` (one `<audio>`, start 300 ms early, stop at `end_ms`+300, `msToSeconds`);
Meeting page skeleton with Transcript tab (click to play, active line highlight).
</objective>
<files_to_modify>meetingone/frontend/src/{features,player,api}/**</files_to_modify>
<acceptance_criteria>`npm run typecheck`, `npm test` (msToSeconds, player reducer, recorder states), `npm run build` pass.</acceptance_criteria>
<constraints>`audio.play()` only inside click handlers. Times in ms in state and props.</constraints>

## Phase 3 – Review and My tasks

### T08 `mnhat/backend-review` – Tasks, confirm, My tasks

<objective>
`GET /meetings/{id}/tasks` (assignee.user_id, work_status, evidence start_ms/end_ms), `GET/PATCH /tasks/{task_id}`
(host only, before confirm, assignee `{user_id}`), `POST /tasks` (manual, evidence required), `PATCH
/segments/{segment_id}` (refused if a quote stops matching), `GET /summary`, `POST /confirm` (409 with unassigned
kept tasks; approved -> `work_status=todo`; read-only after), `DELETE /meetings/{id}` (rows + files),
`GET /me/tasks?status=`, `PATCH /me/tasks/{meeting_id}/{task_id}`; contract test against `docs/openapi.yaml`.
</objective>
<files_to_modify>meetingone/backend/{api,db/repo,schemas,tests}/**</files_to_modify>
<acceptance_criteria>`python -m pytest backend -q` passes incl. confirm-blocked test, read-only test, export validating against both JSON schemas, contract test.</acceptance_criteria>
<constraints>Rule 1: tasks start as draft; confidence never used for decisions.</constraints>

### T09 `mnhat/frontend-review` – Meeting tabs, review, My tasks, home, profile

<objective>
Summary and Tasks tabs with `EvidenceChip`; Review page (edit, add with transcript line picker, assign, approve,
reject, confirm dialog showing the 409 list); finalized read-only state; My tasks list with status select and
evidence playback across meetings; Home (my meetings, tasks due soon); Profile (name, nicknames, password, voice
sample link). MSW off by default (`VITE_MOCK=1` turns it on).
</objective>
<files_to_modify>meetingone/frontend/src/features/**</files_to_modify>
<acceptance_criteria>`npm run typecheck`, `npm test` (deadline formatting with the 23:59 rule, quote highlight), `npm run build` pass.</acceptance_criteria>
<constraints>Members can only change work_status; review actions are host-only in the UI too.</constraints>

### T10 `mnhat/integration-ci` – One-command demo, CI

<objective>
FastAPI serves `frontend/dist` (SPA fallback) when it exists; `scripts/dev.ps1` / `dev.sh` and `scripts/demo.ps1`
start everything; seed script creates demo users and a labelled pre-processed meeting from `data/samples`
(D07); GitHub Actions workflow running pytest, typecheck, test, build; README run instructions.
</objective>
<files_to_modify>meetingone/backend/app.py, meetingone/scripts/*, .github/workflows/ci.yml, meetingone/README.md</files_to_modify>
<acceptance_criteria>After `npm run build`, `uvicorn backend.app:app` serves the app at `http://127.0.0.1:8000/` and deep links work.</acceptance_criteria>
<constraints>The workflow never needs API keys.</constraints>

## Phase 4 – Harden and verify

### T11 `mnhat/e2e-hardening` – End-to-end check and error cases

<objective>
Scripted end-to-end run against the real backend with `PIPELINE=fake`: two users sign up, voice sample upload,
host uploads audio, speakers named, review, confirm, each user sees their tasks, audio endpoint answers Range.
Error cases: unsupported file, Gemini-style failure + retry (fake adapter `FAKE_FAIL=llm`), server restart during
a job, microphone denied UI state.
</objective>
<files_to_modify>meetingone/backend/tests/test_e2e_flow.py, meetingone/backend/services/pipeline_adapter.py, frontend fixes</files_to_modify>
<acceptance_criteria>All backend and frontend checks pass on `mnhat/demo-integration`; manual browser run of the definition of done with the fake adapter.</acceptance_criteria>
<constraints>No new features.</constraints>

### T13 `mnhat/transcript-polish` – Evidence quote highlight, transcript edit, delete

<objective>Mark the evidence quote inside its transcript line (plan: highlighted with a plain substring search);
"show in transcript" from a task; host edits segment text before confirm; delete meeting button.</objective>
<files_to_modify>frontend/src/features/meetings/{TranscriptView,TaskCard,DetailTabs,MeetingPage}.tsx, src/api/meetings.ts</files_to_modify>
<acceptance_criteria>Testing Library test for highlight + editor; typecheck, test, build; checked in the browser.</acceptance_criteria>
<constraints>segment_id never changes; quotes stay exact substrings (rules 4, 5).</constraints>

### T14 `mnhat/mobile-layout` – Screens 06 and 07 on phones

<objective>Figma has mobile frames for 06 and 07 only: make those two responsive.</objective>
<files_to_modify>frontend/src/styles/index.css</files_to_modify>
<acceptance_criteria>No horizontal scroll at 375 px on the meeting tabs and My tasks.</acceptance_criteria>
<constraints>Do not change the desktop layout.</constraints>

### T15 `mnhat/playwright-e2e` – One Playwright flow

<objective>Plan "End to end": sign up, upload, name speakers, review, confirm, see the task in My tasks, click evidence and
assert audio.currentTime, against the real backend with the fake adapter.</objective>
<files_to_modify>frontend/playwright.config.ts, frontend/e2e/*, package.json</files_to_modify>
<acceptance_criteria>npm run e2e passes locally.</acceptance_criteria>
<constraints>No browser download (installed Edge); stays out of CI for now.</constraints>

### T16 `mnhat/demo-runbook` – Demo order, checklist, cost and timing

<objective>Phase 4: demo order (D07) with cost and timing from pipeline_runs; the manual test checklist from the Scope table.</objective>
<files_to_modify>backend/runs.py, docs/demo-runbook.md, docs/test-checklist.md, README.md</files_to_modify>
<acceptance_criteria>pytest passes incl. a test of the report.</acceptance_criteria>
<constraints>No new product features.</constraints>

### T12 / T17 Progress report

<objective>After T01–T11 are merged, write `progress.md` at the repository root: branch, status, summary, files,
install and run instructions.</objective>
