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

# Node.js (pnpm, the Pascal GLB export): the systemd PATH has no nvm, so take its newest.
# pnpm too: a system node without pnpm left the frontend rebuild failing (exit 127).
if { ! command -v node || ! command -v pnpm; } >/dev/null 2>&1 && [ -d "$HOME/.nvm/versions/node" ]; then
  NODE_BIN="$(ls -d "$HOME"/.nvm/versions/node/*/bin 2>/dev/null | sort -V | tail -n 1)"
  [ -n "$NODE_BIN" ] && export PATH="$NODE_BIN:$PATH"
fi

# Rebuild the SPA and the server bundle when missing or older than any frontend
# source/config file, so a service restart never serves a stale UI or scene builder.
if [ ! -f "web/dist/index.html" ] || [ -n "$(find web/src web/index.html web/package.json web/vite.config.ts docs/design/tokens.json -newer web/dist/index.html -print -quit 2>/dev/null)" ]; then
  echo "Building Karkas Desk frontend..."
  pnpm --dir web build
fi

if [ "${KARKAS_AUTH_DISABLED:-false}" != "true" ] && [ -z "${KARKAS_AUTH_TOKENS:-}" ]; then
  echo "WARNING: KARKAS_AUTH_TOKENS is empty: the protected API will reject every request." >&2
fi

# The record store's schema follows the code: apply pending migrations before serving.
if [ -n "${KARKAS_DATABASE_URL:-}" ]; then
  uv run alembic upgrade head
else
  echo "WARNING: KARKAS_DATABASE_URL is empty: issues and other records cannot be stored." >&2
fi

echo "Starting Karkas Desk at http://192.168.88.241:${PORT} (bind ${HOST}:${PORT})"
# http, and https next to it when KARKAS_HTTPS_PORT is set (the 3D editor needs https)
exec uv run python scripts/serve_desk.py --host "$HOST" --port "$PORT"
