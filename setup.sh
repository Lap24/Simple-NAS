#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$(readlink -f "$0")")"

if [[ ! -f app.py || ! -f requirements.txt ]]; then
  echo "ERROR: app.py or requirements.txt is missing from: $PWD" >&2
  exit 1
fi

PYTHON=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)' >/dev/null 2>&1; then
    PYTHON="$candidate"
    break
  fi
done

if [[ -z "$PYTHON" ]]; then
  echo "ERROR: Python 3.10 or newer is required." >&2
  echo "Install it with your Linux distribution's package manager and run setup again." >&2
  exit 1
fi

echo "[1/4] Using $($PYTHON --version)"
echo "[2/4] Creating virtual environment..."
if [[ ! -x .venv/bin/python ]]; then
  "$PYTHON" -m venv .venv
fi

echo "[3/4] Installing/updating Python packages..."
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

echo "[4/4] Preparing storage and checking FFmpeg..."
mkdir -p nas_storage
if command -v ffmpeg >/dev/null 2>&1; then
  echo "FFmpeg is installed: $(command -v ffmpeg)"
else
  echo "FFmpeg was not found. Video trimming will be unavailable until it is installed."
  echo "Debian/Ubuntu: sudo apt install ffmpeg"
  echo "Fedora:        sudo dnf install ffmpeg"
  echo "Arch Linux:    sudo pacman -S ffmpeg"
fi

chmod +x setup.sh start.sh
echo
echo "Setup complete. Start Simple NAS with: ./start.sh"
echo "Storage folder: $PWD/nas_storage"
