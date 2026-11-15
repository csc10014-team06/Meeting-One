-- MeetingOne database (SQLite, localhost). DRAFT for M.Nhật to review.
-- Matches docs/api-contract.md, docs/schemas/transcript.schema.json (1.0.0) and tasks.schema.json (2.0.0).
-- Times of rows: ISO 8601 UTC text. Meeting times: integer milliseconds. Deadlines: local 'YYYY-MM-DDTHH:MM'.
-- Open the connection with:  PRAGMA foreign_keys = ON;  (SQLite does not enforce foreign keys otherwise)

PRAGMA journal_mode = WAL;  -- background job writes while the API reads

-- One uploaded meeting and its processing state (GET /meetings, GET /meetings/{id}/status).
CREATE TABLE meetings (
    meeting_id       TEXT PRIMARY KEY CHECK (meeting_id GLOB '[A-Za-z0-9_.-]*' AND meeting_id NOT GLOB '*[^A-Za-z0-9_.-]*'),
    title            TEXT,
    meeting_date     TEXT NOT NULL CHECK (meeting_date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
    timezone         TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
    -- audio (the file itself stays on disk, outside Git: decision D06)
    audio_path       TEXT NOT NULL,                     -- where the backend stored the upload
    audio_file_name  TEXT,                              -- original name, = transcript audio.file_name
    audio_duration_ms INTEGER CHECK (audio_duration_ms >= 0),
    language         TEXT NOT NULL DEFAULT 'vi-VN',
    -- processing state (values of the API contract; the pipeline diarizes before it transcribes)
    status           TEXT NOT NULL DEFAULT 'queued'
                     CHECK (status IN ('queued', 'diarizing', 'transcribing', 'summarizing', 'done', 'failed')),
    progress         INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    stage_progress   INTEGER CHECK (stage_progress BETWEEN 0 AND 100),
    status_message   TEXT,
    error_code       TEXT,                              -- PipelineError.code when status = 'failed'
    error_message    TEXT,
    error_details    TEXT CHECK (error_details IS NULL OR json_valid(error_details)),
    -- meeting minutes (biên bản): the "summary" of the tasks JSON (decision P04 still open)
    summary          TEXT,
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    started_at       TEXT,
    finished_at      TEXT,
    CHECK ((status = 'failed') = (error_code IS NOT NULL)),
    CHECK (status <> 'done' OR progress = 100)
);
CREATE INDEX meetings_list ON meetings (created_at DESC);  -- GET /meetings (newest first)
CREATE INDEX meetings_status ON meetings (status);

-- Speakers of one meeting (transcript "speakers"). display_name NULL = not named yet (MVP: no voice registration).
CREATE TABLE speakers (
    meeting_id    TEXT NOT NULL REFERENCES meetings (meeting_id) ON DELETE CASCADE,
    speaker_id    TEXT NOT NULL,                        -- 'spk_01'..., never changes
    display_name  TEXT,                                 -- 'Long', 'N.Nhật', ... or NULL
    named_by      TEXT CHECK (named_by IN ('voice_profile', 'reviewer')),
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (meeting_id, speaker_id)
);

-- Transcript segments (transcript "segments"). One row per segment so that evidence can REFERENCE it:
-- a task can never point to a segment that does not exist (CLAUDE.md rule 4).
CREATE TABLE segments (
    meeting_id   TEXT NOT NULL REFERENCES meetings (meeting_id) ON DELETE CASCADE,
    segment_id   TEXT NOT NULL CHECK (segment_id GLOB 'seg_[0-9][0-9][0-9][0-9]*'),  -- stable, never renumbered
    speaker_id   TEXT NOT NULL,
    start_ms     INTEGER NOT NULL CHECK (start_ms >= 0),
    end_ms       INTEGER NOT NULL,
    text         TEXT NOT NULL CHECK (length(text) > 0),
    original_text TEXT,                                 -- set when a reviewer edits text (keeps what the AI heard)
    edited_at    TEXT,
    PRIMARY KEY (meeting_id, segment_id),
    FOREIGN KEY (meeting_id, speaker_id) REFERENCES speakers (meeting_id, speaker_id),
    CHECK (end_ms >= start_ms)
);
CREATE INDEX segments_time ON segments (meeting_id, start_ms);

-- Tasks (tasks "tasks"), each with its review state. AI tasks always start as 'draft' (rule 1).
CREATE TABLE tasks (
    meeting_id     TEXT NOT NULL REFERENCES meetings (meeting_id) ON DELETE CASCADE,
    task_id        TEXT NOT NULL,                       -- 'task_0001'...
    title          TEXT NOT NULL CHECK (length(title) > 0),
    -- assignee: speaker_id only when that person speaks in the meeting; display_name may be set without it (P02)
    assignee_speaker_id   TEXT,
    assignee_display_name TEXT,
    deadline       TEXT CHECK (deadline IS NULL OR deadline GLOB
                   '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]'),  -- local, 23:59 if no time said
    deadline_text  TEXT,                                -- the original words
    confidence     REAL CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),  -- display only (rule 2)
    source         TEXT NOT NULL DEFAULT 'ai' CHECK (source IN ('ai', 'manual')),
    review_status  TEXT NOT NULL DEFAULT 'draft' CHECK (review_status IN ('draft', 'approved', 'rejected')),
    reviewed_by    TEXT,
    reviewed_at    TEXT,
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (meeting_id, task_id),
    FOREIGN KEY (meeting_id, assignee_speaker_id) REFERENCES speakers (meeting_id, speaker_id),
    CHECK (review_status = 'draft' OR reviewed_at IS NOT NULL)
);
CREATE INDEX tasks_assignee ON tasks (assignee_display_name, review_status);  -- "all tasks of Vy", "drafts"
CREATE INDEX tasks_review ON tasks (meeting_id, review_status);

-- Evidence of a task: the segment + exact quote it came from (rule 5: at least one per task, checked by the API).
-- A segment that is used as evidence cannot be deleted (rule 4): checked at COMMIT (deferred), so deleting a whole
-- meeting (which also deletes its evidence) still works.
CREATE TABLE task_evidence (
    meeting_id  TEXT NOT NULL,
    task_id     TEXT NOT NULL,
    position    INTEGER NOT NULL CHECK (position >= 1),
    segment_id  TEXT NOT NULL,
    quote       TEXT NOT NULL CHECK (length(quote) > 0),
    PRIMARY KEY (meeting_id, task_id, position),
    FOREIGN KEY (meeting_id, task_id) REFERENCES tasks (meeting_id, task_id) ON DELETE CASCADE,
    FOREIGN KEY (meeting_id, segment_id) REFERENCES segments (meeting_id, segment_id)
        ON DELETE NO ACTION DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX evidence_segment ON task_evidence (meeting_id, segment_id);

-- One row per AI step run: model, tokens, cost estimate, repairs/rejections of the model output (debugging, cost).
CREATE TABLE pipeline_runs (
    run_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id   TEXT NOT NULL REFERENCES meetings (meeting_id) ON DELETE CASCADE,
    step         TEXT NOT NULL CHECK (step IN ('speech', 'llm')),
    model        TEXT,
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    ok           INTEGER NOT NULL CHECK (ok IN (0, 1)),
    info         TEXT CHECK (info IS NULL OR json_valid(info))  -- TranscriptResult.report / TasksResult.info
);
CREATE INDEX runs_meeting ON pipeline_runs (meeting_id, run_id);

-- ---------- triggers ----------
CREATE TRIGGER meetings_touch AFTER UPDATE ON meetings FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN UPDATE meetings SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE meeting_id = NEW.meeting_id; END;

CREATE TRIGGER tasks_touch AFTER UPDATE ON tasks FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN UPDATE tasks SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
      WHERE meeting_id = NEW.meeting_id AND task_id = NEW.task_id; END;

-- Naming a speaker (PUT /meetings/{id}/speakers/{speaker_id}) also renames the tasks assigned to that speaker_id,
-- like ai.pipeline.rename_speaker does on the JSON.
CREATE TRIGGER speakers_rename AFTER UPDATE OF display_name ON speakers FOR EACH ROW
BEGIN
    UPDATE tasks SET assignee_display_name = NEW.display_name
     WHERE meeting_id = NEW.meeting_id AND assignee_speaker_id = NEW.speaker_id;
    UPDATE speakers SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE meeting_id = NEW.meeting_id AND speaker_id = NEW.speaker_id AND updated_at = OLD.updated_at;
END;

-- Editing a segment's text keeps the AI's original once.
CREATE TRIGGER segments_edit AFTER UPDATE OF text ON segments FOR EACH ROW WHEN NEW.text <> OLD.text
BEGIN
    UPDATE segments SET original_text = COALESCE(OLD.original_text, OLD.text),
                        edited_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE meeting_id = OLD.meeting_id AND segment_id = OLD.segment_id;
END;
