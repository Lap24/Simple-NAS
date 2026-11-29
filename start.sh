#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$(readlink -f "$0")")"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "ERROR: Python virtual environment not found. Run ./setup.sh first." >&2
  exit 1
fi

cat <<'EOF'
==========================================
           Simple NAS - Starting
==========================================
Open http://localhost:5000 in your browser.
Other devices on your LAN can use this computer's local IP address.
Press Ctrl+C to stop the server.
EOF
exec ".venv/bin/python" app.py
