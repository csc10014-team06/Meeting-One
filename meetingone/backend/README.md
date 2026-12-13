# backend

FastAPI + SQLite (SQLAlchemy 2, Alembic). Kế hoạch: technical plan 15/11; API: `docs/openapi.yaml`.

```
app.py            create_app(): migrate, purge expired sessions, job runner, restart recovery, serve frontend/dist
settings.py       .env: DATA_DIR, PIPELINE (fake|real), SESSION_DAYS, JOB_WORKERS, MAX_UPLOAD_MB, FAKE_*
seed.py           demo accounts + one labelled pre-processed meeting (D07)
db/               models.py, session.py, repo.py, migrations/ (0001 = draft schema.sql, 0002 = accounts, 0003 = projects, 0004 = guests, 0005 = multi-assignee `task_assignees`, 0006 = avatar, 0007 = search index, 0008 = planned meetings + e-mail outbox), schema.sql + store.py (draft, kept)
api/              auth, users, voice, meetings, plans, transcript (+ speakers), tasks (+ confirm, delete), my_tasks, errors, deps
services/         jobs.py (one worker thread, two phases), storage.py (files + ffmpeg), pipeline_adapter.py (ONLY import of ai.pipeline), security.py, mail.py (generic SMTP outbox queue), meet.py (Google Meet links), plan_mail.py (planned-meeting e-mails)
tests/            pytest + TestClient with the fake adapter (never calls DeepInfra / Gemini)
```

Chạy: `python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000` (từ `meetingone/`). Docs: http://127.0.0.1:8000/api/v1/docs
