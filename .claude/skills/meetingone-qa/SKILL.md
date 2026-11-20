---
name: meetingone-qa
description: Build test plans, test cases, bug reports and regression checklists for MeetingOne (ASR/diarization, LLM task extraction, backend API, UI review) against the team's ground truth. Use when asked "what should we test", when preparing the integration test/demo, writing test cases for a new feature, or reporting a bug. (MeetingOne-specific companion to qa-test-planner.)
---
# QA test planner (MeetingOne)

QA + data owner: Vy. Ground truth: `data/scripts/` (xlsx + `kichban3.*.tsv`). Never put real audio in tests.

## 1. Test plan (for one feature or one release round)
```
# Test plan: <feature> — <date>
Scope / out of scope
Main risks (ranked)
Environment: localhost, Python version, ASR/LLM provider + model, data used
Test types: unit (offline pytest) | contract (schema) | eval (ground truth) | API | UI/E2E | manual
Entry / exit criteria (e.g. 0 Critical bugs, task recall >= X)
Schedule + owner
```

## 2. Mandatory MeetingOne cases (always check)
| ID | Case | Expected |
|---|---|---|
| NEG-01 | "Không giao Long làm X" / ASR drops "không" | no task for Long; if ASR dropped the word, the reviewer sees the evidence and can fix it |
| SUG-01 | "hay giao Hân làm không?" nobody accepts | no task |
| CHG-01 | Owner/deadline changed at the end | 1 task, the final value |
| DUP-01 | Recap at the end of the meeting | tasks are not duplicated |
| NAME-01 | "Nhật làm đi" (ambiguous) | assignee empty/unknown, not guessed |
| DL-01 | Only the day is said, no time | `YYYY-MM-DDT23:59`, `deadline_text` keeps the original sentence |
| DL-02 | "thứ Năm", "mai", "hôm nay" | computed from the meeting date, correct Asia/Ho_Chi_Minh timezone |
| DL-03 | No deadline | `deadline: null` |
| EVD-01 | Every task | >= 1 evidence, segment exists, quote verbatim |
| SEG-01 | Edit segment text | segment_id unchanged; evidence never points to a missing segment |
| DIA-01 | 7 people -> diarization gives 6 speakers / segment overlaps 2 people | UI lets the user change the speaker; a task is not silently given to the wrong person |
| UP-01 | Upload wav/mp3/m4a/webm, >200 MB, wrong format, odd file names (`../`, unicode) | right types accepted; the rest rejected clearly |
| ERR-01 | API 429/503/timeout, missing key | error with a code, no hang, no empty result reported as success |
| HITL-01 | A new AI task | always Draft; no path auto-approves by confidence |

## 3. Test case format
`ID | Preconditions | Steps | Data | Expected | Actual | Pass/Fail | Notes/evidence`

## 4. Bug report
```
Title: [Area] Short symptom
Severity: Critical (wrong data / leaked secret / auto-approve) | High | Medium | Low
Steps to reproduce (numbered) · Data (sample file, segment_id — never attach real audio to anything public)
Expected vs Actual · Log/screenshot · Commit/branch · Suggested owner (Roles table)
```

## 5. Automation
Prefer turning cases into offline pytest (`ai/*/tests/`, mocked API) and eval scripts against the ground truth;
UI uses Playwright (skill `e2e-testing`). State which cases still have to be tested by hand.
