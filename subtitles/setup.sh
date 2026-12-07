#!/usr/bin/env bash
# Installs what burn_subs.py needs:
#   - whisper.cpp (whisper-cli), via Homebrew on macOS (on Linux/Windows build or install it yourself)
#   - a Python virtual environment with Pillow, in subtitles/.venv
#   - the Whisper large-v3 model (~3 GB), in subtitles/models/
# Then run burn_subs.py with subtitles/.venv/bin/python.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"

if ! command -v whisper-cli >/dev/null; then
  if command -v brew >/dev/null; then brew install whisper-cpp
  else echo "Install whisper.cpp (whisper-cli) first: https://github.com/ggml-org/whisper.cpp"; exit 1; fi
fi
command -v ffmpeg >/dev/null || { echo "Install ffmpeg first"; exit 1; }
[ -x "$DIR/.venv/bin/python" ] || python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install --quiet --upgrade pillow

mkdir -p "$DIR/models"
M="$DIR/models/ggml-large-v3.bin"
if [ ! -s "$M" ]; then
  curl -fL --progress-bar -o "$M.part" "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3.bin"
  mv "$M.part" "$M"
fi
echo "Ready: whisper-cli $(command -v whisper-cli), Pillow in $DIR/.venv, model $M"
