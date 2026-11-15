# AI pipeline: integration guide (backend)

One import gives the backend the whole AI part: **audio → transcript → summary + task list**.
Code: `meetingone/ai/` (public module: `ai/pipeline.py`). Owners: N.Nhật (speech), Truyền (LLM); integration: M.Nhật.

## Install
```bash
cd meetingone
pip install -e .            # core: requests, numpy, scipy, jsonschema (no torch)
pip install -e ".[dev]"     # + pytest
pip install -e ".[voice]"   # only for the voice-sample naming test feature (torch, speechbrain; large)
```
Needs `ffmpeg` on PATH and Python ≥ 3.9. Use the editable install (`-e`): the code reads the JSON schemas from
`meetingone/docs/schemas/`. Check: `python -m pytest -q` (offline, no keys).

## Configuration (`meetingone/.env`, never committed)
| Variable | Default | Meaning |
|---|---|---|
| `DEEPINFRA_API_KEY` | – | diarization + transcription (DeepInfra) |
| `LLM_API_KEY` (or `GEMINI_API_KEY`) | – | summary + tasks (Gemini) |
| `LLM_MODEL` | `gemini-4-hydrogen` | Gemini model id |
| `LLM_FALLBACK_MODELS` | – | comma-separated models tried if the main one is overloaded (HTTP 503) |
| `LLM_THINKING` | model default | e.g. `low` for faster answers |
| `LLM_TIMEOUT` / `LLM_RETRIES` | 300 / 6 | seconds per attempt / attempts per model |
| `ASR_WORKERS` | 4 | parallel transcription requests (lower on HTTP 429) |
| `SPEAKER_THRESHOLD` | 0.35 | voice-sample naming only |
| `MAX_UPLOAD_MB` | 200 | upload limit |
| `DEEPINFRA_PRICE_PER_MIN` | – | only for the cost estimate in reports |

`Config.from_env()` reads `.env` from the current folder, then the environment. You can also build `Config(...)` yourself.

## API
```python
from ai.pipeline import Config, PipelineError, check_audio_file, process_meeting, rename_speaker

cfg = Config.from_env()
check_audio_file(upload_path, cfg.max_upload_mb)          # in the POST handler, before queueing (fast)

def job(meeting_id, upload_path, meeting_date):           # in a background worker / thread (takes minutes)
    try:
        r = process_meeting(upload_path, meeting_id=meeting_id, meeting_date=meeting_date, config=cfg,
                            on_progress=lambda ev: db.save_status(meeting_id, ev.status, ev.progress,
                                                                  ev.stage_progress, ev.message))
        db.save(meeting_id, transcript=r.transcript, tasks=r.tasks)   # + status "draft" per task (see below)
        db.save_status(meeting_id, "done", 100)
    except PipelineError as e:
        db.save_status(meeting_id, "failed", error=e.to_dict())       # {"code", "message", "details"}
```

| Function | Returns | Use |
|---|---|---|
| `check_audio_file(path, max_upload_mb=200)` | `Path` | validate an upload (exists, wav/mp3/m4a/webm, size) |
| `process_meeting(audio_path, *, meeting_id, meeting_date=None, config=None, voice_samples=None, workdir=None, reuse_raw=False, on_progress=None)` | `MeetingResult(.transcript, .tasks, .transcript_report, .tasks_info)` | whole flow behind `POST /meetings` |
| `transcribe_meeting(...)` (same arguments) | `TranscriptResult(.transcript, .report)` | speech only |
| `extract_tasks(transcript, *, meeting_date=None, config=None, workdir=None, reuse_raw=False, on_progress=None)` | `TasksResult(.tasks, .info)` | LLM only (e.g. re-run after the reviewer fixed the transcript) |
| `rename_speaker(transcript, tasks, speaker_id, display_name)` | `None` (edits in place) | `PUT /meetings/{id}/speakers/{speaker_id}` |
| `validate_transcript(doc)`, `validate_tasks(doc, transcript=None)` | raises if invalid | check stored/edited JSON |

- `meeting_id`: letters, digits, `_ . -` (it becomes the transcript's `meeting_id`). `meeting_date`: `YYYY-MM-DD`
  the meeting **took place** (default today); relative deadlines ("thứ Năm", "mai") are resolved from it.
- `.transcript` follows `docs/schemas/transcript.schema.json` (1.0.0); `.tasks` follows
  `docs/schemas/tasks.schema.json` (2.0.0: `summary`, deadlines `YYYY-MM-DDTHH:MM`, 23:59 when only a day was said).
- `workdir=None` (default): a temporary folder, deleted afterwards (no audio copy left). Pass a folder to keep the raw
  API responses for debugging; `reuse_raw=True` then re-runs without calling the APIs.
- Blocking calls; one meeting per call; several meetings can run in parallel threads (watch the APIs' rate limits).

## Progress → `GET /meetings/{id}/status`
`on_progress(ev)` receives `ProgressEvent(stage, status, progress, stage_progress, message)`:

| stage | status (API contract) | overall progress |
|---|---|---|
| `converting` | `diarizing` | 0–3 |
| `diarizing` | `diarizing` | 3–20 |
| `transcribing` (per speaker turn) | `transcribing` | 20–70 |
| `naming_speakers` (only with voice samples) | `transcribing` | 70–75 |
| `summarizing` (one LLM call, can take minutes) | `summarizing` | 75–99 |
| `done` | `done` | 100 |

`progress` never decreases. Note the order: diarization runs **before** transcription. An exception inside your
callback is ignored (it never stops the pipeline). The callback runs in the worker thread.

## Errors
`PipelineError.code` (codes of `docs/api-contract.md`), `.message`, `.details`, `.to_dict()`:

| code | when |
|---|---|
| `invalid_request` | missing/corrupt/empty audio, bad `meeting_id` or `meeting_date`, invalid transcript given to `extract_tasks` |
| `unsupported_media_type` | extension not wav/mp3/m4a/webm |
| `file_too_large` | > `MAX_UPLOAD_MB` |
| `diarization_failed` | DeepInfra diarization error or no speaker turns |
| `asr_failed` | DeepInfra transcription error or no text |
| `llm_failed` | Gemini failed after retries and fallback models (`details.errors` per model) |
| `internal_error` | missing API key, output that fails schema validation, bugs |

## What the backend adds
- Task review `status` (`draft` for every new task, then `approved` / `rejected`) and `updated_at`: not produced by the
  pipeline (rule 1: AI only creates drafts).
- Speaker names: in the MVP there are no voice samples, so every `display_name` is `null`; the reviewer names speakers
  (`rename_speaker` also updates the tasks assigned to that speaker). Tasks may name a person who is not a named
  speaker yet: `assignee = {speaker_id: null, display_name: "Vy"}`.

## Timing, cost, privacy
- 14 min meeting: diarization + ~100–150 transcription requests (parallel) + one LLM call; the LLM step can take
  minutes and Gemini may answer HTTP 503 (overloaded): the pipeline backs off and retries, then tries
  `LLM_FALLBACK_MODELS`.
- Gemini free tier: Google may use prompts/answers to improve its products. Scripted test meetings only; real
  meetings need the paid tier (decision D06 spirit). Never log transcripts at INFO level.

## Command line (same pipeline)
```bash
meetingone-ai --audio data/audio/MEETING.wav --out ai/out/run1 --meeting-date 2026-11-09   # or: python -m ai.pipeline ...
```
Test harnesses with reports and evaluation: `python -m ai.speech.run_test`, `python -m ai.llm.run_extract`,
`ai.speech.eval_gt`, `ai.llm.eval_tasks` (see `ai/speech/README.md`, `ai/llm/README.md`).
