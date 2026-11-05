#!/usr/bin/env bash
# Make a working copy for ASR/diarization: WAV, 16 kHz, mono, 16-bit. The original is never changed.
# Usage: scripts/convert-audio.sh path/to/original.m4a   ->  path/to/original.16k.wav
set -euo pipefail
in="$1"
out="${in%.*}.16k.wav"
ffmpeg -y -i "$in" -ac 1 -ar 16000 -c:a pcm_s16le "$out"
echo "wrote $out"
