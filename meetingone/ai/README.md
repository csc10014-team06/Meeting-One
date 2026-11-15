# MeetingOne AI: start here

What this folder does: **meeting audio → transcript (who said what, when) → meeting summary + task list**.
The backend uses it through **one module, `ai.pipeline`**. Detailed reference: [`docs/ai-pipeline.md`](../docs/ai-pipeline.md).

```
upload.m4a ──► diarization (who speaks when) ──► transcription per speaker turn ──► transcript.json
                     DeepInfra                        DeepInfra                        │
                                                                                       ▼
                                          tasks.json (summary + tasks, drafts) ◄── Gemini
```

## 1. Set up (once, ~10 min)
Run every command from the `meetingone/` folder, one line at a time.

1. Python 3.9+ and ffmpeg:
   ```bash
   python3 --version
   ```
   ```bash
   ffmpeg -version
   ```
   No ffmpeg? macOS: `brew install ffmpeg`. Ubuntu: `sudo apt install ffmpeg`.
2. A virtual environment, then install the package:
   ```bash
   python3 -m venv .venv
   ```
   ```bash
   source .venv/bin/activate
   ```
   ```bash
   python -m pip install -e ".[dev]"
   ```
   Add `[voice]` (`".[dev,voice]"`) only if you want to test naming speakers from voice samples (installs torch, large).
3. Keys: copy `.env.example` to `.env` and fill in (ask Long for the keys; **never commit `.env`**):
   ```
   DEEPINFRA_API_KEY=...
   LLM_API_KEY=...
   LLM_MODEL=gemini-4-hydrogen
   ```
4. Check that everything works (offline, no keys used, ~2 s):
   ```bash
   python -m pytest -q
   ```
   Expected: `45 passed`.

## 2. Try it on a recording
Real recordings are private: keep them in `data/audio/` (git-ignored). Ask Long for `MeetingOne_KichBan3.wav`.
```bash
meetingone-ai --audio data/audio/MeetingOne_KichBan3.wav --out ai/out/run1 --meeting-id kichban3 --meeting-date 2026-11-09
```
You see progress lines (`[ 35% transcribing ] turn 40/145`), then `OK: ...`. Results in `ai/out/run1/`
(git-ignored): `kichban3.transcript.json` and `kichban3.tasks.json`. A 14 min meeting takes a few minutes and costs
a few cents (DeepInfra) + one Gemini call. Add `--reuse-raw` to re-run from the saved API answers for free.

Check the result against the script:
```bash
python -m ai.speech.eval_gt --pred ai/out/run1/kichban3.transcript.json --gt data/scripts/kichban3.ground_truth.tsv
```
```bash
python -m ai.llm.eval_tasks --pred ai/out/run1/kichban3.tasks.json --gt data/scripts/kichban3.tasks_ground_truth.tsv
```

## 3. Use it in the backend
```python
from ai.pipeline import Config, PipelineError, check_audio_file, process_meeting, rename_speaker

cfg = Config.from_env()                      # reads meetingone/.env

# POST /meetings: validate fast, save the file, queue a job, answer 202 at once
check_audio_file(saved_path, cfg.max_upload_mb)      # raises PipelineError (unsupported_media_type, file_too_large, ...)

# background job (thread / worker): takes minutes, never run it inside the request
def run_job(meeting_id, saved_path, meeting_date):
    try:
        r = process_meeting(saved_path, meeting_id=meeting_id, meeting_date=meeting_date, config=cfg,
                            on_progress=lambda ev: db.set_status(meeting_id, ev.status, ev.progress, ev.message))
        for t in r.tasks["tasks"]:
            t["status"] = "draft"            # AI only creates drafts (rule 1); the reviewer approves
        db.save(meeting_id, transcript=r.transcript, tasks=r.tasks)
        db.set_status(meeting_id, "done", 100)
    except PipelineError as e:
        db.set_status(meeting_id, "failed", error=e.to_dict())   # {"code", "message", "details"}

# PUT /meetings/{id}/speakers/{speaker_id}: the reviewer names "Speaker 1"
rename_speaker(transcript, tasks, "spk_01", "Long")    # edits both in place, then save them
```
Things to know:
- **Outputs**: `r.transcript` follows `docs/schemas/transcript.schema.json`; `r.tasks` follows
  `docs/schemas/tasks.schema.json` (format 2.0.0: `summary`, deadlines `YYYY-MM-DDTHH:MM`, 23:59 when only a day was said).
- **Speaker names are `null`** (no voice registration in the MVP): show "Chưa xác định người nói" and let the reviewer
  name them with `rename_speaker`. A task can name a person who is not a named speaker yet:
  `assignee = {"speaker_id": null, "display_name": "Vy"}`.
- **Progress**: `ev.status` is the API contract value (`diarizing → transcribing → summarizing → done`), `ev.progress`
  0..100 never goes down. The last step (Gemini) is one call: progress waits at 75 % for up to a few minutes.
- **meeting_date** = the day the meeting took place (`YYYY-MM-DD`); "thứ Năm", "mai" are resolved from it.
- Every error is a `PipelineError` with a contract code (table in `docs/ai-pipeline.md`).

## 4. Troubleshooting (problems we really hit)
| Symptom | Fix |
|---|---|
| `No module named numpy` / wrong Python in the traceback | the venv is not active: `source .venv/bin/activate`, then use `python` (not `python3`) |
| `zsh: unknown file attribute` or `command not found: --...` | paste commands one line at a time; zsh does not ignore `# comments`; a line ending `\` must have nothing after it |
| `Error opening input file ... No such file` | wrong audio path: `ls data/audio` and use the exact name |
| `internal_error ... API_KEY is not set` | add the key to `meetingone/.env` (run commands from `meetingone/`) |
| Gemini `HTTP 404 ... no longer available` | the model id is retired: set `LLM_MODEL` to a current id from Google AI Studio |
| Gemini `HTTP 503 high demand` | Google overloaded: the pipeline waits and retries; set `LLM_FALLBACK_MODELS`, or try later |
| Gemini very slow / `no answer within 300 s` | `LLM_THINKING=low` and/or `LLM_TIMEOUT=600` |
| `HTTP 429` (rate limit) | lower `ASR_WORKERS` (DeepInfra) or wait (Gemini free tier) |
| `git pull`: divergent branches | you have local commits: `git pull --rebase origin <branch>` (check what they are first) |

## 5. Rules that must not break (from CLAUDE.md)
- AI output is a **draft**; `confidence` is display only (never auto-approve).
- Every task has evidence `{segment_id, quote}`; the pipeline already rejects quotes that are not exact.
- **Never commit** `.env`, audio, voice samples or anything in `*/out*/` (all git-ignored).
- Gemini free tier: Google may use the data; scripted test meetings only, real meetings need the paid tier.

## Folder map
| Path | What |
|---|---|
| `ai/pipeline.py` | **public API** for the backend |
| `ai/config.py`, `ai/errors.py` | `Config.from_env()`, `PipelineError` + codes |
| `ai/speech/` | diarization + transcription (+ optional voice naming); `run_test` CLI, `eval_gt` (owner N.Nhật) |
| `ai/llm/` | Gemini prompt, checks of the model output, `run_extract` CLI, `eval_tasks` (owner Truyền) |
| `ai/tests/`, `ai/*/tests/` | offline tests (`python -m pytest -q`) |
