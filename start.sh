#!/usr/bin/env bash
# FlowRadar one-command start for Mac/Linux: ./start.sh
set -e
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env
if [ ! -f web/dist/index.html ]; then
  echo "Building the web app (first time only)..."
  (cd web && npm install && npm run build)
fi
cd backend
python3 -m pip install -q -r requirements.txt
echo "Starting FlowRadar on http://localhost:8080 (Ctrl+C to stop)"
python3 -m flowradar
