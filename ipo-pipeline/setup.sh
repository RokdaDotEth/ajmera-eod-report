#!/usr/bin/env bash
# Setup script for the Claude Code cloud environment (Ubuntu 24.04, runs as root, result is cached).
# Paste this into the environment's "Setup script" box, or run it from the repo root.
set -euo pipefail
if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then echo "Not a cloud session; skipping installs."; exit 0; fi
apt-get update -y
apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 fontconfig
python3 -m pip install --break-system-packages \
  "weasyprint==70.0" "pymupdf>=1.26" "segno>=1.6" "opencv-python-headless>=4.10" "numpy>=2.0" "pillow>=11.0" \
  "google-api-python-client>=2.150" "google-auth>=2.35"
