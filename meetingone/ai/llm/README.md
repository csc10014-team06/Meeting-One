# ai/llm

> The backend should not call these scripts: it imports `ai.pipeline` (see `docs/ai-pipeline.md`).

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

## Extraction harness (Gemini)

```bash
cd meetingone
pip install -r ai/llm/requirements.txt
# .env: LLM_API_KEY=<Gemini key>  LLM_MODEL=gemini-4-hydrogen   (never commit .env)
# model: LLM_MODEL in .env (default gemini-4-hydrogen; gemini-2.5-flash returns 404 for new API users)
python -m ai.llm.run_extract --transcript PATH/<id>.transcript.json --out ai/llm/out/run1 --meeting-date 2026-11-09
python -m ai.llm.eval_tasks --pred ai/llm/out/run1/<id>.tasks.json --gt data/scripts/kichban3.tasks_ground_truth.tsv
```
`--meeting-date` is the day the meeting took place. Relative words ("thứ Năm", "mai", "hôm nay") are resolved from it,
so set it when the transcript's `meeting_date` is only the processing date. `--reuse-raw` re-uses the saved answer.

How it works:
1. **Prompt** (`prompt.py`): rules above + team list with aliases ("Nhật Nguyễn" = N.Nhật, "Nhật Đặng" = M.Nhật) +
   meeting date and weekday + every segment as `seg_id | mm:ss | name: text`.
2. **Gemini** (`gemini.py`, REST, no SDK): JSON output forced by a response schema; default temperature (recommended for Gemini 3); retries HTTP 429
   with the wait time Gemini returns (free tier rate limits).
3. **Nothing from the model is trusted** (`extract.py`): the assignee must be a team name (else `null`; a bare "Nhật" is
   ambiguous -> `null`); `speaker_id` is filled only if that person speaks in the transcript; every `segment_id` must
   exist and every `quote` must be an exact part of that segment (same words with different spacing/case are repaired
   to the exact text; anything else is removed); a task left without evidence is dropped. The model gives the deadline
   day and the time separately; the code applies **23:59 when no time of day was said** (D10).
4. **Output** validated against `docs/schemas/tasks.schema.json` (format 2.0.0) + exact-quote check; fails loudly.

Output files (in `--out`, git-ignored): `<id>.tasks.json` (summary + tasks), `<id>.extract_report.md` (task table,
every repair/rejection, tokens), `<id>.llm_raw.json` (raw answer), `<id>.prompt.txt` (what was sent),
`<id>.tasks_eval.md` (after `eval_tasks`).

**Privacy:** on the Gemini free tier, Google may use prompts and answers to improve its products. Use it for the
scripted test meetings only; real meetings need the paid tier (or another provider). Check Google's current terms.

`data/scripts/kichban3.tasks_ground_truth.tsv`: the 7 required tasks of Kịch bản 3 + acceptable optional ones.
Drafted from the script (SEG_056 recap); **Vy to check**.

Tests (offline, fake Gemini): `python -m pytest ai/llm/tests -q`
