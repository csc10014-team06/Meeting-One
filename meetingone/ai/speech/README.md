# ai/speech

> The backend should not call these scripts: it imports `ai.pipeline` (see `docs/ai-pipeline.md`).

ASR + diarization experiments (owner: N.Nhật). This folder holds a **test harness** for the whole speech part:
meeting audio -> who spoke when -> what they said -> who they are -> `transcript.json` in the agreed format
(`docs/schemas/transcript.schema.json`, format_version 1.0.0; fields are not renamed).

> **Voice-profile naming is a TEST.** `CLAUDE.md` lists voice registration / identifying people by voice as *out of MVP
> scope*. Voice samples are **biometric data**: never commit them (see below).

## Pipeline
1. **Working copy**: 16 kHz mono WAV in `--out` (same ffmpeg settings as `scripts/convert-audio.sh`); the original is never modified.
2. **Diarization**: DeepInfra `nvidia/Nemotron-3-Diarization` on the whole meeting in **one** request (so speaker ids
   are consistent) -> speaker turns (`speaker_segments`). Raw response: `<id>.raw.diarization.json`.
3. **Transcription per turn**: the audio is cut at the turns (same-speaker turns < 0.5 s apart joined, max 30 s per
   clip, 150 ms padding, turns < 0.3 s dropped) and **each clip is transcribed separately** with
   `nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B` (`--workers` parallel requests, `language=vi`). The response's
   top-level `text` is used; segment times come from the diarization turns. Raw responses: `<id>.raw.turns.json`.
4. **Naming**: ECAPA (`speechbrain/spkrec-ecapa-voxceleb`) centroid per member from `--samples`, centroid per diarized
   speaker from 2 s windows inside its turns, cosine-similarity matrix, **Hungarian** 1:1 assignment. Below
   `--threshold` (0.35) -> `display_name: null` (never guess, P02). Extra speakers (more voices than members) stay null.
5. **Output**: segments sorted by time, ids `seg_0001`..., `speaker_id` `spk_01`... in order of first appearance,
   times in integer **milliseconds**. Validated with `jsonschema` + declared speakers + time order; **fails loudly**.

### Why per-turn transcription (Kịch bản 3, 13:46, 7 speakers, 2026-11-15)
The Transcribe model's **segment and word timestamps do not match the audio** (e.g. Hân's line stamped at 1 s, said at
~19 s; 30-40 s gaps), with or without `diarize=true`, while its full `text` is accurate and in order. So nothing may be
matched by those timestamps. Results with `eval_gt` against the script:

| Strategy | WER vs script | Speaker acc. by name | Turns correct |
|---|---|---|---|
| Transcribe `diarize=true` + ECAPA clustering | 83 % | 41 % | 32 % |
| Diarization model + Transcribe timestamps | 83 % | 63 % | 42 % |
| **Diarization model + transcribe per turn (this harness)** | **19.6 %** | **100 %** | **100 %** |

The first two strategies were removed from the code; they are in the Git history (before commit "Remove strategies
that did not work"). WER is approximate (the script is what people were asked to say). One scripted meeting only:
check other recordings before relying on it.

## Setup
```bash
cd meetingone
python -m venv .venv && source .venv/bin/activate
pip install -r ai/speech/requirements.txt      # needs ffmpeg on PATH; torch/speechbrain are big downloads
cp .env.example .env                            # then set DEEPINFRA_API_KEY=... (only in .env, never in Git)
```
The ECAPA model is downloaded from Hugging Face on first run into `pretrained_models/` (git-ignored).

## Run
```bash
python -m ai.speech.run_test --audio data/audio/MEETING.wav --out ai/speech/out/run1 [--samples voice_samples] \
    [--meeting-id meetingone_demo_004] [--meeting-date 2026-11-14] [--threshold 0.35] [--workers 4] [--price-per-min X]
```
Paste commands one line at a time in zsh (comments starting with `#` are not ignored there).

`--samples` layouts (several clips per person are fine; names are case/diacritic-insensitive, trailing numbers ignored):
`voice_samples/Long/a.wav, ...` **or** `voice_samples/long_01.wav, nnhat_01.wav, mnhat_01.wav, truyen_01.wav, ...`.
Members: Long, N.Nhật, Truyền, M.Nhật, Hân, Diệu, Vy. A bare "Nhat" is rejected as ambiguous (use `nnhat` / `mnhat`).
Aim for 20-60 s of clean speech per person.

`--reuse-raw` re-uses the saved raw responses in `--out` (no API cost), e.g. after changing `--threshold` or the samples.
On HTTP 429 (rate limit) use `--workers 1`.

## Output files (in `--out`)
| File | Content |
|---|---|
| `<id>.16k.wav` | working copy of the recording |
| `<id>.raw.diarization.json` | raw diarization response |
| `<id>.raw.turns.json` | one raw transcription response per turn clip |
| `<id>.transcript.json` | the result, schema-valid |
| `<id>.report.md` / `.report.json` | similarity matrix, naming, talk time per speaker, timings, audio sent, estimated cost |

All of these contain real voices/text. `ai/speech/out*/`, `voice_samples/` and `*.16k.wav` are git-ignored; keep `--out`
and samples inside those paths (or outside the repo).

## Check the result
Against the ground-truth script (`SEG_001 <tab> long_th <tab> "text"`, `PART` rows ignored):
```bash
python -m ai.speech.eval_gt --pred ai/speech/out/run1/meetingone_demo_004.transcript.json --gt data/scripts/kichban3.ground_truth.tsv
```
Writes `<id>.eval.md/.json`: approximate WER, speaker accuracy by name (diarization + naming), accuracy after the best
1:1 mapping (diarization only), confusion matrix, ✅/❌ per script turn.

Look at a raw API response in its original order (checks timestamps/fields):
```bash
python -m ai.speech.inspect_raw ai/speech/out/run1/meetingone_demo_004.raw.diarization.json
```
Always also listen to a few segments: open the audio at the printed times and check the voice matches the name.

## Tests
```bash
python -m pytest ai/speech/tests -q
```
Offline (no API key, audio or torch): naming rules, diarization parsing, turn clips, request format, Hungarian +
threshold, schema validation and order, report, ground-truth evaluation, and an end-to-end run with fake API calls and a
fake embedder on synthetic tones (needs ffmpeg), including `--reuse-raw`.

## Known limits
- Tested on one scripted meeting. Overlapping speech, interruptions and very short turns (< 0.3 s, dropped) are untested.
- A segment is one diarization turn (up to 30 s), not one sentence.
- `--threshold` was not tuned beyond this meeting; check the similarity table in the report.
- Diarization of a meeting much longer than ~25 min in one request is untested (upload size limit unknown).
- Cost is only estimated from audio sent x the price you provide; no price is built in.
