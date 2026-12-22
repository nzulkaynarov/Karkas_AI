#!/usr/bin/env bash
# The stock Pascal editor (official runtime, unchanged) for karkas-pascal.service.
# Loopback only: people reach it through the portal's gateway (services/pascal_gateway.py),
# which checks the portal sign-in, so Pascal trusts its proxy (PASCAL_AUTH=proxy).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ -f ".env" ]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

# The systemd PATH has no nvm and /usr/bin/node is older: take nvm's newest Node.
if [ -d "$HOME/.nvm/versions/node" ]; then
  NODE_BIN="$(ls -d "$HOME"/.nvm/versions/node/*/bin 2>/dev/null | sort -V | tail -n 1)"
  [ -n "$NODE_BIN" ] && export PATH="$NODE_BIN:$PATH"
fi

export PASCAL_AUTH=proxy
# Objects the catalog lacks (a ceiling light, a 60 cm basin) are authored through the MCP
# (add_object); Pascal compiles their modules in its own sandbox only with this on.
export PASCAL_SERVER_SCRIPT_COMPILE=1
UPSTREAM="${KARKAS_PASCAL_UPSTREAM:-http://127.0.0.1:3211}"
PORT="${UPSTREAM##*:}"
PORT="${PORT%%/*}"

# The CLI version is pinned in web/package.json together with the editor packages.
exec "$ROOT_DIR/web/node_modules/.bin/pascal" start --foreground --port "$PORT"
