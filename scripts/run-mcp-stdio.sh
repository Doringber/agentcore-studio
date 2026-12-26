#!/usr/bin/env bash
# Launch the AgentCore Studio MCP server on stdio.
# stdout is reserved for MCP frames; diagnostics go to stderr only.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [ -x "$ROOT/.venv/bin/python" ]; then
  PYTHON="$ROOT/.venv/bin/python"
elif [ -x "$ROOT/.venv/bin/python3" ]; then
  PYTHON="$ROOT/.venv/bin/python3"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON="python3"
else
  PYTHON="python"
fi

if ! "$PYTHON" -c "import mcp, fastapi" >/dev/null 2>&1; then
  echo "AgentCore Studio MCP dependencies are missing. Install with:" >&2
  echo "  $PYTHON -m pip install -r apps/api/requirements.txt" >&2
  exit 1
fi

export AGENTCORE_STUDIO_ROOT="$ROOT"
export AGENTCORE_MODE="${AGENTCORE_MODE:-local}"
export PYTHONPATH="$ROOT/apps/api:$ROOT${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONUNBUFFERED=1

exec "$PYTHON" -m apps.api.mcp_server
