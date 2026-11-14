# ai/speech

ASR + diarization experiments (owner: N.Nhật). This folder now also holds a **test harness** for the whole speech part:
transcription -> diarization -> speaker labelling -> `transcript.json` in the agreed format
(`docs/schemas/transcript.schema.json`, format_version 1.0.0; fields are not renamed).

> **Voice-profile labelling is a TEST.** `CLAUDE.md` lists voice registration / identifying people by voice as *out of MVP scope*.
> The harness only measures whether it could work. Voice samples are **biometric data**: never commit them (see below).

## Pipeline (current default)
1. Diarization model (`nvidia/Nemotron-3-Diarization`) on the whole meeting -> speaker turns (reliable times).
2. The audio is cut at those turns (same-speaker turns < 0.5 s apart joined, max 30 s per clip, 150 ms padding) and
   **each turn is transcribed separately** with the Transcribe model (`--workers` parallel requests). Its top-level
   `text` is used. Reason: on Kịch bản 3 the Transcribe model's segment/word timestamps did not match the audio (lines of
   different speakers swapped, gaps of 30-40 s), even without `diarize=true`, while its full `text` was in the right
   order and accurate. Segment times therefore come from the diarization turns. Raw responses: `<id>.raw.turns.json`.
3. Each diarization speaker is named from the voice samples (ECAPA + Hungarian, threshold -> null).

Result on Kịch bản 3 (13:46, 7 speakers, scripted; `eval_gt` vs the script), 2026-11-15:

| Strategy | WER vs script | Speaker acc. by name | Turns correct |
|---|---|---|---|
| Transcribe `diarize=true` + our ECAPA labels | 83 % | 41 % | 32 % |
| Diarization model + Transcribe timestamps (`--text-source asr`) | 83 % | 63 % | 42 % |
| **Diarization model + transcribe per turn (default)** | **19.6 %** | **100 %** | **100 %** |

WER is approximate: the script is what people were asked to say, not an exact transcript.
One scripted meeting only; check it on other recordings before relying on it.

The older strategies are kept for comparison: `--text-source asr` (one Transcribe call, matched by its timestamps),
`--diarization asr|ecapa`.

## Pipeline details
1. **Convert** the recording to a 16 kHz mono WAV working copy (same ffmpeg settings as `scripts/convert-audio.sh`) inside `--out`. The original is never modified.
2. **ASR + API diarization**: DeepInfra **native** endpoint `POST https://api.deepinfra.com/v1/inference/nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B` with multipart `audio`, `diarize=true`, `chunk_level=segment` (`--chunk-level`), `language=vi` (dropped automatically if the API rejects it). It returns `segments[{start,end,speaker,text}]` in seconds, so transcription and diarization come from one call. `--api openai` uses the OpenAI-compatible endpoint instead (timestamps but **no** speakers; the first real run used it by mistake, which is why everything depended on ECAPA clustering). Audio longer than `--chunk-s` (default 1500 s = 25 min, so a 13-20 min meeting is **one request** and the API speaker ids stay consistent) is cut into chunks sent with `--overlap-s` (5 s) extra audio on each side; each chunk "owns" the segments whose midpoint lies in its own part, so overlaps are not duplicated; times are re-offset to absolute ms. The **raw response of every chunk is saved** as `<id>.raw.chunkNN.json`.
3. **Diarization (explicit approach)**: **default `--diarization model`**: a separate call to the dedicated
   **`nvidia/Nemotron-3-Diarization`** model (native endpoint, whole meeting in one request so speaker ids are consistent;
   raw response saved as `<id>.raw.diarization.json`). Its turns are merged with the ASR **word** timestamps: each word
   takes the speaker of the turn it overlaps, and segments are split where the speaker changes (also at ASR segment
   boundaries and pauses > 1.5 s). The ASR call is then made without `diarize=true`. This replaced the transcription
   model's built-in `diarize=true`, which scored only 50 % speaker accuracy on Kịch bản 3 while the diarization model's demo
   matched the script. `--text-source diarization`: use the text/words the diarization model returns as well (no Transcribe call,
   same clock as its speaker turns); compare both with `eval_gt`. `--diarization asr`: old behaviour, the transcription model's labels are used (`speaker_0`, `speaker_1`...). If the audio needed several requests, ids are prefixed per chunk (`c1:speaker_0`) because they are not comparable across requests, and are linked with ECAPA (Hungarian on centered centroids, `--link-threshold`). With `--diarization ecapa` (or `--no-api-diarize`, `--api openai`) or `--mode window`, our own ECAPA diarization runs: the ASR segments act as the VAD, each segment is cut into 2 s windows (1 s hop) and embedded with ECAPA. Then:
   - **Centering** (default on, `--no-center` to disable): the meeting-wide mean embedding is subtracted before clustering. With one microphone/room the shared channel dominates ECAPA and everyone falls into one cluster (seen in the first real run: one 493 s "Long" cluster that matched every member at 0.5-0.8).
   - **`--num-speakers K`** (recommended): over-cluster into 3K groups, fold groups with less than `--min-cluster-s` (15 s) of speech into the nearest big group, then merge the most similar groups until at most K remain. Outlier windows can no longer take a speaker slot.
   - Without `--num-speakers`: agglomerative clustering with `--cluster-threshold` (cosine distance, default 0.8 for centered embeddings) + the same small-cluster folding.
   - **`--mode window`** (alternative): every window is scored directly against the member voice profiles; it gets a member only if the similarity is >= `--window-threshold` (0.30) and beats the 2nd best by `--window-margin` (0.05). Leftover windows are clustered into anonymous speakers (`display_name: null`). More robust when the clustering fails, but relies even more on voice profiles (out of MVP scope, test only).
4. **Labelling** (cluster mode; with the diarization model the ECAPA windows are taken inside its turns): ECAPA centroid per member (from `--samples`) and per diarized speaker; cosine-similarity matrix; **Hungarian** 1:1 assignment (`scipy.optimize.linear_sum_assignment`); similarity below `--threshold` (default 0.35, tune it) -> **unknown**: `display_name: null` (never guess, P02). More clusters than members (7 people coming out as 8 speakers) -> the extra clusters stay unknown; fewer clusters -> some members unused.
5. **Merge**: each ASR segment gets the speaker with the largest time overlap. Segments where a second speaker covers >= 25 % are listed as *overlap cases* in the report. Times are integer **milliseconds**; ids `seg_0001`...; `speaker_id` = `spk_01`... in order of first appearance (per meeting, like the sample files).
6. **Output** is validated with `jsonschema` (plus: every segment speaker is declared, `end_ms >= start_ms`); the run **fails loudly** if invalid.

## Setup
```bash
cd meetingone
python -m venv .venv && source .venv/bin/activate
pip install -r ai/speech/requirements.txt      # needs ffmpeg on PATH; torch/speechbrain are big downloads
cp .env.example .env                            # then set DEEPINFRA_API_KEY=... (only in .env, never in Git)
```
The ECAPA model (`speechbrain/spkrec-ecapa-voxceleb`) is downloaded from Hugging Face on first run into `pretrained_models/` (git-ignored).

## Run
```bash
python -m ai.speech.run_test --audio PATH/meeting.m4a --samples PATH/voice_samples --out ai/speech/out/run1 \
    [--meeting-id meetingone_demo_004] [--meeting-date 2026-11-14] [--threshold 0.35] [--cluster-threshold 0.5] \
    [--num-speakers 7] [--price-per-min 0.00X]
```
`--samples` layouts (several clips per person are fine; names are case/diacritic-insensitive, trailing numbers ignored):
`voice_samples/Long/a.wav, b.wav, ...` **or** `voice_samples/long_01.wav, vy_01.wav, nnhat_01.wav, mnhat_01.wav, truyen_01.wav, han_01.wav, dieu_01.wav`.
Members: Long, N.Nhật, Truyền, M.Nhật, Hân, Diệu, Vy. A bare "Nhat" is rejected as ambiguous: use `nnhat` / `mnhat` (naming rule). Aim for 20-60 s of clean speech per person.

Recommended first try: `--num-speakers 7`; compare with `--mode window`. The report lists every cluster merge.
A run saves `<id>.raw.meta.json` (chunk plan, api); `--reuse-raw` reads it so the chunks match the saved raw files.
Use `--reuse-raw` to re-run diarization/labelling from the saved raw API responses without paying for ASR again.

## Output files (in `--out`)
| File | Content |
|---|---|
| `<id>.16k.wav` | working copy of the recording |
| `<id>.raw.chunkNN.json` | raw DeepInfra response per chunk (check the real shape here) |
| `<id>.raw.turns.json` | one Transcribe response per diarization turn (default text source) |
| `<id>.raw.diarization.json` | raw response of the diarization model |
| `<id>.raw.meta.json` | chunk plan + API options of the run that produced the raw files |
| `<id>.transcript.json` | the result, schema-valid |
| `<id>.report.md` / `.report.json` | similarity matrix, assignment, talk time per speaker, timings, audio sent and estimated cost |

All of these contain real voices/text. `ai/speech/out*/`, `voice_samples/`, `*.16k.wav` and raw responses are git-ignored; keep `--out` and samples inside those paths (or outside the repo).

## Compare with the ground-truth script
```bash
python -m ai.speech.eval_gt --pred ai/speech/out/run3/meetingone_demo_004.transcript.json --gt data/scripts/kichban3.ground_truth.tsv
```
Ground truth = the script sheet copied as text (`SEG_001 <tab> long_th <tab> "text"`, `PART` rows ignored; usernames map to
display names). Words are aligned without timestamps. Writes `<id>.eval.md/.json` next to the transcript: approximate WER
vs the script, speaker accuracy by name (diarization + labelling), accuracy after the best 1:1 mapping (diarization only),
a confusion matrix and a ✅/❌ per script turn.

## Tests
```bash
cd meetingone && python -m pytest ai/speech/tests -q
```
Offline: merge, Hungarian + threshold, ms conversion, chunk stitching, schema validation, report, plus an end-to-end glue test with a fake ASR/embedder on synthetic tones (needs ffmpeg). No API key, audio or torch needed.

## Known limits
- The native response shape is taken from the DeepInfra model page example; `chunk_level=segment` vs `word` and whether `language` is accepted are not verified. Check the raw file of the first native run. The max upload size per request is unknown (a 20 min 16 kHz WAV is ~38 MB): lower `--chunk-s` if a request is rejected.
- Real ECAPA runs, the real API and thresholds (`--threshold`, `--cluster-threshold`) are **untested** on real Vietnamese meetings; expect to tune them.
- The default thresholds were chosen on synthetic data only; tune them on real meetings with the report.
- No separate VAD and no overlap-speech handling: windows are one speaker each; a segment is not split between two speakers (it is flagged as an overlap case). Short back-channel segments (< 2 s) give weak embeddings.
- Similar voices may be merged into one cluster (7 -> 6 speakers) or one person split in two; the report shows both.
- Cost is only estimated from audio sent x the price you provide; no price is built in.
