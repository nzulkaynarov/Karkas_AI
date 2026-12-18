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

# Reuse Graphviz dot bundled inside FreeCAD runtime when system dot is absent
if ! command -v dot >/dev/null 2>&1 && [ -x "/data/luna-cad/runtime/freecad/usr/bin/dot" ]; then
  export PATH="/data/luna-cad/runtime/freecad/usr/bin:$PATH"
fi

if [ ! -f "web/dist/index.html" ]; then
  echo "Building Karkas Desk frontend..."
  pnpm --dir web build
fi

echo "Starting Karkas Desk at http://192.168.88.241:${PORT} (bind ${HOST}:${PORT})"
exec uv run uvicorn karkas_ai.app:app --host "$HOST" --port "$PORT"
