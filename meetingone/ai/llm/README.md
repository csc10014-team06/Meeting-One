# ai/llm

Prompt, task-extraction tests and evaluation (owner: Truyền).

## Output format the LLM must produce (agreed, format_version 2.0.0)

Schema: `docs/schemas/tasks.schema.json`. Example: `data/samples/meetingone_demo_001.tasks.json`.

```json
{
  "format_version": "2.0.0",
  "meeting_id": "meetingone_demo_002",
  "timezone": "Asia/Ho_Chi_Minh",
  "source": "transcript",
  "summary": "optional minutes text",
  "tasks": [
    {
      "task_id": "task_0001",
      "title": "what has to be done",
      "assignee": { "speaker_id": "spk_02", "display_name": "M.Nhật" },
      "deadline": "2026-10-30T23:59",
      "deadline_text": "Trước ngày 30 tháng 10",
      "evidence": [ { "segment_id": "seg_0002", "quote": "exact words from that segment" } ],
      "confidence": 0.97
    }
  ]
}
```

Differences from the old test outputs (`data/samples/legacy/`):

| Old | Agreed |
|---|---|
| `task` | `title` |
| `assignee: "M.Nhật"` | `assignee: { speaker_id, display_name }` (take `speaker_id` from the transcript's `speakers`) |
| `deadline: "Trước ngày 30 tháng 10"` | `deadline: "2026-10-30T23:59"` (local date + time; **23:59 when no time of day is said**, D10; `null` if no day is known) + `deadline_text` with the original words |
| `source_segment_ids: ["seg_0002"]` | `evidence: [{ segment_id, quote }]` — the quote must be an exact piece of that segment's text |
| (missing) | `task_id`, `confidence` (`null` if there is no score) |

Rules: never guess a deadline (`null`), never assign an unconfirmed suggestion, a later change of owner or
deadline wins, a negative sentence ("không giao...") is not a task. Check the output with the JSON schema
before saving it.
