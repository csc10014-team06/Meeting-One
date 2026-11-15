# Database (SQLite) — DRAFT

Draft by Claude for **M.Nhật** (backend owner) to review and change. Files: `schema.sql` (tables), `store.py`
(reference helpers, standard-library `sqlite3`), `tests/test_schema.py` (`python -m pytest backend/db -q`).

Why a database: the pipeline runs in the background for minutes while the API answers status polls; results must
survive restarts; reviewers edit tasks and name speakers afterwards; the API lists and filters meetings and tasks.
SQLite: one file (`DATABASE_URL=sqlite:///./meetingone.db`, `*.db` git-ignored: it holds real meeting content).

## Tables
```
meetings 1─┬─* speakers ─────────────┐
           ├─* segments ──(speaker)──┘   * = many
           ├─* tasks ──* task_evidence ──(segment)──> segments
           └─* pipeline_runs
```
| Table | Holds | Filled from |
|---|---|---|
| `meetings` | upload (audio path, date, title), processing `status`/`progress`/error, `summary` | POST /meetings, `on_progress`, tasks `summary` |
| `speakers` | `spk_01`… and `display_name` (NULL until named) | transcript `speakers`; PUT speakers |
| `segments` | `seg_0001`…, speaker, `start_ms`, `end_ms`, `text` (+ `original_text` after an edit) | transcript `segments` |
| `tasks` | task fields + `review_status` draft/approved/rejected, `reviewed_by/at` | tasks `tasks`; PATCH tasks |
| `task_evidence` | `{segment_id, quote}` per task, in order | tasks `evidence` |
| `pipeline_runs` | model, tokens/cost info, repairs of the model output per AI step | `TranscriptResult.report`, `TasksResult.info` |

## Team rules enforced by the database
- Rule 1: every task starts `draft`; `approved`/`rejected` requires `reviewed_at`.
- Rule 3: times are integer ms; `end_ms >= start_ms`.
- Rule 4: `segment_id` is a key (never renumbered); evidence must point to an existing segment, and a segment used
  as evidence cannot be deleted (checked at commit). Editing text keeps the AI's `original_text`.
- Rule 5: `store.save_result` refuses a task without evidence (whole save rolled back).
- D10: `deadline` must be `YYYY-MM-DDTHH:MM`. Statuses and error codes follow `docs/api-contract.md`.
- Naming a speaker also renames the tasks assigned to that `speaker_id` (trigger, same as `ai.pipeline.rename_speaker`).

## Use with the AI pipeline
```python
from ai.pipeline import Config, PipelineError, process_meeting
from backend.db import store

conn = store.connect("meetingone.db")                 # one connection per thread
store.create_meeting(conn, mid, audio_path=saved, meeting_date="2026-11-09", title="Họp tuần 3")
try:                                                  # in the background job, with its own connection
    r = process_meeting(saved, meeting_id=mid, meeting_date="2026-11-09", config=Config.from_env(),
                        on_progress=lambda ev: store.set_status(conn, mid, ev.status, ev.progress, ev.stage_progress, ev.message))
    store.save_result(conn, mid, r.transcript, r.tasks)
    store.set_status(conn, mid, "done", 100)
except PipelineError as e:
    store.set_status(conn, mid, "failed", 0, error=e.to_dict())

store.export_transcript(conn, mid)                    # GET /meetings/{id}/transcript
store.export_tasks(conn, mid, review_status="draft")  # GET /meetings/{id}/tasks?status=draft
store.review_task(conn, mid, "task_0001", "approved", reviewed_by="Long", deadline="2026-11-10T21:00")
store.rename_speaker(conn, mid, "spk_02", "N.Nhật")   # PUT /meetings/{id}/speakers/spk_02
```
Exports are checked in the tests against `transcript.schema.json` and `tasks.schema.json` (2.0.0).

## Open questions for M.Nhật
1. **Users / login**: no `users` table yet; `reviewed_by` is free text. Needed for the MVP?
2. **Re-processing** a meeting (e.g. new LLM run after transcript edits): replace tasks, or keep old versions?
3. **Audio retention**: delete the upload after processing, or keep it for "play evidence" in the UI (the frontend
   needs it for that)? Where on disk?
4. **Summary** lives in `meetings.summary` (P04 still open).
5. **Unknown assignee** (P02): stored as both assignee columns NULL.
6. ORM or plain SQL? This draft is plain SQL; it maps 1:1 to SQLAlchemy models if preferred.
