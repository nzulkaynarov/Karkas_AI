#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ -f ".env" ]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

HOST="${KARKAS_HOST:-0.0.0.0}"
PORT="${KARKAS_PORT:-8090}"

if [ ! -f "web/dist/index.html" ]; then
  echo "Building Karkas Desk frontend..."
  pnpm --dir web build
fi

echo "Starting Karkas Desk at http://192.168.88.241:${PORT} (bind ${HOST}:${PORT})"
exec uv run uvicorn karkas_ai.app:app --host "$HOST" --port "$PORT"
