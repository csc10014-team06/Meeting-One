# MeetingOne

[![CI](https://github.com/csc10014-team06/Meeting-One/actions/workflows/ci.yml/badge.svg)](https://github.com/csc10014-team06/Meeting-One/actions/workflows/ci.yml)

MeetingOne turns a meeting recording into a transcript, a summary and a task list, then sends the approved tasks to
Trello. Each task the AI finds links to the sentence it came from, so the host can listen to it before approving.
The app is built for Vietnamese meetings; its interface is in Vietnamese and English.

Course project CS252, team 6.

## Demo

[![Watch the MeetingOne demo on YouTube](https://img.youtube.com/vi/sSGzDTFFX7o/maxresdefault.jpg)](https://www.youtube.com/watch?v=sSGzDTFFX7o)

[Watch the demo on YouTube](https://www.youtube.com/watch?v=sSGzDTFFX7o) (4:40, in English).

## How it works

```mermaid
flowchart TD
    A[Schedule a meeting<br/>optional] --> B[Upload the recording]
    B --> C[AI separates the speakers<br/>and transcribes]
    C --> D{{Checkpoint 1<br/>host names the speakers}}
    D --> E[AI drafts the summary and tasks]
    E --> F{{Checkpoint 2<br/>host edits and confirms}}
    F --> G[Trello cards]
    F --> H[Minutes: PDF or Markdown]
    G --> I[Member flags a wrong task]
    I --> J[Host fixes the card in Trello<br/>and resolves the flag]
```

The times link to that part of the demo video.

1. **Set up your profile** ([1:00](https://www.youtube.com/watch?v=sSGzDTFFX7o&t=60s)). Record a voice sample of about
   30 seconds so the app can recognise you, and link your Trello username so cards can be assigned to you.
2. **Create a project and schedule a meeting** ([1:12](https://www.youtube.com/watch?v=sSGzDTFFX7o&t=72s)). Attendees get
   an e-mail invitation and a reminder one hour before the start. The Google Meet link can be created by the app or
   pasted in.
3. **Upload the recording** ([1:50](https://www.youtube.com/watch?v=sSGzDTFFX7o&t=110s)). WAV, MP3, M4A or WebM, up to
   200 MB. For a scheduled meeting, the project and attendees are already filled in. The host must tick that everyone
   agreed to be recorded.
4. **Checkpoint 1: name the speakers** ([2:17](https://www.youtube.com/watch?v=sSGzDTFFX7o&t=137s)). The app suggests a
   name for each voice from the voice samples. The host plays a clip, corrects any mistake and confirms.
5. **Checkpoint 2: review the tasks** ([2:43](https://www.youtube.com/watch?v=sSGzDTFFX7o&t=163s)). The AI drafts the
   summary and the tasks. Clicking a task's timestamp plays the original sentence. The host edits, removes or adds
   tasks, then confirms.
6. **Export** ([3:13](https://www.youtube.com/watch?v=sSGzDTFFX7o&t=193s)). Each approved task becomes a card on the
   project's Trello board, with its assignee, deadline and quotes. A meeting that belongs to no project is not sent to
   Trello. The minutes can be saved as PDF or Markdown.
7. **Ask and search** ([3:43](https://www.youtube.com/watch?v=sSGzDTFFX7o&t=223s)). Ask a question about one meeting and
   get an answer that links to the transcript, or search the transcripts of all your meetings.
8. **Flag a wrong task** ([3:59](https://www.youtube.com/watch?v=sSGzDTFFX7o&t=239s)). A member reports the problem from
   "My tasks". The host fixes the card in Trello and resolves the flag.

### What the AI may and may not do

- It only writes drafts. Nothing reaches Trello until the host confirms the meeting.
- Every task it proposes must quote the transcript exactly. Tasks without a valid quote are dropped.
- It does not guess. An unknown assignee or deadline stays empty for the host to fill in.
- The confidence score is only displayed. It never approves or assigns anything.
- "Ask the meeting" checks its citations against the transcript, and answers "not found" when none is valid.

## Quick start

You need [Python 3.11](https://www.python.org/downloads/) and [Node.js](https://nodejs.org/) 20 or newer. You do not need
API keys to try the app, and ffmpeg is installed with the Python packages.

**Windows (PowerShell)**

```powershell
git clone https://github.com/csc10014-team06/Meeting-One.git
cd Meeting-One
powershell -ExecutionPolicy Bypass -File meetingone\scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File meetingone\scripts\demo.ps1
```

**macOS / Linux**

```bash
git clone https://github.com/csc10014-team06/Meeting-One.git
cd Meeting-One
bash meetingone/scripts/setup.sh
bash meetingone/scripts/demo.sh
```

Open <http://127.0.0.1:8000> and sign in as `long@meetingone.test`. The test password is `DEMO_PASSWORD` in
[`backend/seed.py`](meetingone/backend/seed.py). This account hosts a sample meeting that is ready for checkpoint 2
(its audio is only a test tone).

`setup` is needed once: it installs the packages, creates `meetingone/.env` and adds the demo accounts.

> **Without API keys the AI is simulated:** every upload returns the same sample meeting, and the app shows a
> test-mode banner. Add the keys below to process your own recordings.

## Configuration

Settings live in `meetingone/.env`, which is never committed. Restart the app after changing it. Only the first row is
needed for real transcripts and tasks; everything else is optional.

| To enable | Set in `.env` | Without it |
|---|---|---|
| Real AI | `DEEPINFRA_API_KEY` (speech) and `LLM_API_KEY` (summary, tasks, Ask) | Simulated AI |
| Trello export | `TRELLO_API_KEY`, `TRELLO_TOKEN`, `TRELLO_WORKSPACE_ID` ([setup guide](meetingone/docs/trello-setup.md)) | Simulated export, nothing is sent |
| Invitation and reminder e-mails | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | In-app notifications only |
| Automatic Google Meet links | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN` | Paste a link by hand |

- **Which LLM key to use:** the default `LLM_MODEL` is a DeepSeek model on DeepInfra, so `LLM_API_KEY` is a DeepInfra key.
  To use Gemini instead, set `LLM_MODEL` to a `gemini-*` model and `LLM_API_KEY` to a Gemini key.
- **Speaker name suggestions** need an extra package with a large download (PyTorch). Without it, the host names every
  speaker by hand. From `meetingone/`, with the virtual environment active: `python -m pip install -e ".[voice]"`

All options are explained in [`.env.example`](meetingone/.env.example).

### Privacy

With the real AI on, meeting audio goes to DeepInfra and the transcript goes to the LLM provider. Trello receives the
tasks and their quotes, but never the full transcript or the audio. Recordings, voice samples and the database stay in
`meetingone/var/` on the machine that runs the app, and Git ignores that folder.

## Architecture

| Part | Built with | Role |
|---|---|---|
| [`frontend/`](meetingone/frontend) | React, TypeScript, Vite, Tailwind CSS | Web interface |
| [`backend/`](meetingone/backend) | FastAPI, SQLAlchemy, SQLite | API, accounts, background jobs, Trello and e-mail |
| [`ai/speech/`](meetingone/ai/speech) | NVIDIA Nemotron models on DeepInfra, SpeechBrain ECAPA | Speaker separation, transcription, voice matching |
| [`ai/llm/`](meetingone/ai/llm), [`ai/ask/`](meetingone/ai/ask) | DeepSeek on DeepInfra, or Gemini | Summary, tasks, questions about a meeting |

The backend runs the AI in a background job and pauses it at checkpoint 1, because the LLM needs the speakers' names to
work out who owns each task. All code is in [`meetingone/`](meetingone); its `data/` folder holds sample meetings and
`docs/` the specifications.

## Development

Start the backend on port 8000 and the frontend on port 3000, both with live reload, then open <http://localhost:3000>:

```powershell
powershell -ExecutionPolicy Bypass -File meetingone\scripts\dev.ps1
```

On macOS / Linux: `bash meetingone/scripts/dev.sh`. The API reference is at <http://127.0.0.1:8000/api/v1/docs>.

The tests never call a paid API:

| Tests | Run in | Command |
|---|---|---|
| AI and backend | `meetingone/`, virtual environment active | `python -m pytest -q` |
| Frontend | `meetingone/frontend/` | `npm run typecheck` and `npm test` |
| End to end (needs Microsoft Edge) | `meetingone/frontend/` | `npm run e2e` |

To contribute, work on your own branch and open a pull request to `main`. Never commit `.env`, API keys or real
recordings.

## Documentation

| Document | Content |
|---|---|
| [`meetingone/README.md`](meetingone/README.md) (Vietnamese) | Detailed setup, sharing the app over HTTPS, backups |
| [`decisions.md`](meetingone/docs/decisions.md) | What the team decided and why |
| [`ai-pipeline.md`](meetingone/docs/ai-pipeline.md) | How the AI pipeline works and its error codes |
| [`openapi.yaml`](meetingone/docs/openapi.yaml), [`schemas/`](meetingone/docs/schemas) | API contract and JSON formats |
| [`planned-meetings-guide.vi.md`](meetingone/docs/planned-meetings-guide.vi.md) (Vietnamese) | Scheduling, e-mail and Google Meet setup |
| [`demo-runbook.md`](meetingone/docs/demo-runbook.md), [`test-checklist.md`](meetingone/docs/test-checklist.md) | Demo script and manual tests |

## Team

| Member | Role |
|---|---|
| Long | Project manager, backend support |
| N.Nhật | AI: speech recognition and speaker separation |
| Truyền | AI: prompts, summary and task extraction |
| M.Nhật | Backend and database |
| Hân | Frontend |
| Diệu | UI/UX design |
| Vy | QA and test data |
