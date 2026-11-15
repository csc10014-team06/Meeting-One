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

## Open (not decided yet)
| ID | Issue |
|---|---|
| P01 | Which ASR/diarization API is official (N.Nhật benchmark, due 05/11 in the tracker). |
| P02 | How to represent an unknown / ambiguous assignee in JSON (two people named Nhật; "Nhật làm đi"). Truyền + M.Nhật to propose. |
| P03 | Date of the rehearsal before the demo (decide after the 06/11 integration test). |
| P04 | RESOLVED: the LLM test outputs `tasks_result_002/003.json` were converted to the agreed tasks schema (old files in `data/samples/legacy/`). Open follow-up: where the meeting summary (biên bản) lives. For now it is an optional `summary` field in the tasks JSON; Truyền + Long to confirm or move it to its own file. |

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
