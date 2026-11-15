---
name: meetingone-frontend
description: Design and build MeetingOne's UI (upload audio, transcript + evidence + audio playback, task review Draft -> edit -> approve) following the Figma and the v2 prototype — clear, accessible, works on desktop and mobile. Use when building a screen/component, reviewing UI, or turning Figma/the prototype into code. (MeetingOne-specific companion to frontend-designer.)
---
# Frontend designer (MeetingOne)

Source of truth for the look: Figma (link in `meetingone/CLAUDE.md`, owner Diệu) and
`meetingone/prototype/meetingone-v2.html` (reference only, not production code). The frontend stack is not chosen yet —
ask Hân before picking a framework/library.

## Product rules (never break)
- Every AI task is shown as **Draft** until a reviewer clicks confirm; the approve button must be an explicit user action.
- `confidence` is only a reference label (e.g. "AI ~70% sure"); no "all good" colouring, and never used for sorting into auto-approval.
- Every task has **evidence**: click -> scroll to the segment, highlight the quote, play audio from `start_ms/1000`.
- Unknown assignee/deadline -> show "Chưa xác định người phụ trách" / "Chưa có hạn", plus the original `deadline_text`;
  a defaulted 23:59 deadline must be visible to the reviewer as a default.
- Two people named Nhật: always display N.Nhật / M.Nhật.

## Process
1. List the screen states: empty, uploading (progress), processing (long pipeline -> per-step status), error
   (`PipelineError` code -> a plain Vietnamese sentence + what to do), with data, editing, approved.
2. Take layout/spacing/colour/typography from Figma; if missing, use consistent design tokens (CSS variables), never scattered hard-coded values.
3. Aesthetic direction: clean, easy to read Vietnamese with diacritics (font with full diacritic support), moderate
   information density for long review sessions; avoid generic "AI UI" (purple gradients, shadow cards everywhere).
4. Accessibility (skill `frontend-a11y`): form labels, keyboard control for task review and the audio player, visible
   focus, AA contrast, never colour alone for status.
5. Call the API exactly as in `docs/api-contract.md` / `docs/openapi.yaml`; receive time in ms, convert to seconds only for audio playback.
6. **Verify for real**: open it in a browser, take screenshots at desktop (1440px) and mobile (390px), try the flow
   upload -> review -> approve; Playwright can be used (skill `e2e-testing`). Attach the screenshots/paths to the report.

## UI review checklist
- [ ] Matches Figma (spacing, text, colour) or the deviations are listed with reasons
- [ ] All states: loading / empty / error / success
- [ ] Draft vs Approved clearly distinct; no auto-approve action
- [ ] Evidence click -> correct segment + audio at the right moment
- [ ] Desktop + mobile do not break, no horizontal scroll
- [ ] Main actions usable by keyboard + screen reader
