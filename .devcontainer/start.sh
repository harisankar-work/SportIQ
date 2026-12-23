#!/usr/bin/env bash
# Runs every time the codespace starts: the analysis API on port 8000 (inside the codespace only)
# and the web app on port 3000. Safe to run again; servers already running are left alone.
set -u
cd "$(dirname "$0")/.."
up() { curl -fsS -o /dev/null "$1" 2>/dev/null; }

if [ ! -x services/cv/.venv/bin/python ] || [ ! -d apps/web/.next ]; then
  echo "Setup has not finished. Run: bash .devcontainer/setup.sh, then: bash .devcontainer/start.sh" >&2
  exit 0
fi

if ! up http://127.0.0.1:8000/health; then
  (cd services/cv && nohup .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 \
     > /tmp/sportiq-api.log 2>&1 &)
fi
if ! up http://127.0.0.1:3000; then
  (cd apps/web && nohup npm run start -- --port 3000 > /tmp/sportiq-web.log 2>&1 &)
fi

for _ in $(seq 1 60); do up http://127.0.0.1:3000 && up http://127.0.0.1:8000/health && break; sleep 1; done
if up http://127.0.0.1:3000 && up http://127.0.0.1:8000/health; then
  echo "SportIQ is running. Open the PORTS tab and click the globe next to port 3000 (SportIQ)."
else
  echo "SportIQ did not start; see /tmp/sportiq-api.log and /tmp/sportiq-web.log" >&2
fi
