#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

python3 -m pip install -q -r apps/api/requirements.txt
if [ ! -d apps/web/node_modules ]; then
  (cd apps/web && npm install)
fi

export AGENTCORE_STUDIO_ROOT="$ROOT"
export AGENTCORE_MODE=local
export PYTHONPATH="$ROOT/apps/api:$ROOT"

python3 -m uvicorn app.main:app --app-dir apps/api --host 0.0.0.0 --port 8000 &
API_PID=$!
trap 'kill $API_PID >/dev/null 2>&1 || true' EXIT

for i in $(seq 1 40); do
  if curl -sf http://127.0.0.1:8000/health >/dev/null; then
    break
  fi
  sleep 0.25
done

echo "AgentCore Studio API: http://127.0.0.1:8000"
echo "AgentCore Studio UI:  http://127.0.0.1:3000"
cd apps/web
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 npm run dev
