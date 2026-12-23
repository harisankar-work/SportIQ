#!/usr/bin/env bash
# Runs once, when the codespace is created: installs the analysis service and the web app,
# fetches the detector weights and the demo clips. Takes several minutes.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=services/cv/.venv/bin/python

echo "== Analysis service (Python 3.12, OpenCV)"
python3 -m venv services/cv/.venv
"$PY" -m pip install --quiet --upgrade pip
"$PY" -m pip install --quiet -r services/cv/requirements.txt

echo "== Detector weights (YOLOX-S, Apache-2.0, checksum-pinned)"
"$PY" scripts/fetch_models.py \
  || echo "!! Weights not fetched: analyses will use the classical detector. Retry: $PY scripts/fetch_models.py" >&2

echo "== Demo clips (Wikimedia Commons, licence-checked)"
"$PY" scripts/fetch_demo_clips.py \
  || echo "!! Demo clips not fetched; the built-in synthetic demo still works. Retry: $PY scripts/fetch_demo_clips.py" >&2

echo "== Web app (production build; NEXT_PUBLIC_SPORTIQ_API_URL=${NEXT_PUBLIC_SPORTIQ_API_URL:-unset})"
(cd apps/web && npm ci --no-audit --no-fund && npm run build)

echo "Setup done."
