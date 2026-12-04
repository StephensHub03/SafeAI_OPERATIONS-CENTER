#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
if ! command -v npm >/dev/null 2>&1 || ! command -v python3 >/dev/null 2>&1; then
  echo "SafeAI dashboard requires npm and Python 3.10+." >&2
  exit 1
fi
if [ ! -d "$ROOT/.venv" ]; then python3 -m venv "$ROOT/.venv"; fi
"$ROOT/.venv/bin/pip" install -q -r "$ROOT/requirements.txt"
if [ ! -d "$ROOT/frontend/node_modules" ]; then (cd "$ROOT/frontend" && npm ci --legacy-peer-deps); fi
(cd "$ROOT" && "$ROOT/.venv/bin/uvicorn" backend.main:app --host 127.0.0.1 --port 8000 > /tmp/safeai-api.log 2>&1 & echo $! > /tmp/safeai-api.pid)
trap 'kill "$(cat /tmp/safeai-api.pid)" 2>/dev/null || true' EXIT INT TERM
cd "$ROOT/frontend"
npm run dev -- --host 127.0.0.1
