#!/usr/bin/env bash
# Single entry point for the WSL host: check/apply the hybrid MCP config.
# Does NOT restart OpenCode automatically; prints the exact restart command.
set -euo pipefail

CONFIG="${ADMINBOT_OPENCODE_CONFIG:-/home/main/private-config/opencode.jsonc}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ ! -f "$CONFIG" ]; then
  echo "config not found: $CONFIG" >&2
  echo "set ADMINBOT_OPENCODE_CONFIG to the host opencode.jsonc path" >&2
  exit 2
fi

case "${1:-}" in
  --check)
    python3 "$HERE/apply_mcp_hybrid_wsl.py" --config "$CONFIG" --check
    ;;
  --apply)
    python3 "$HERE/apply_mcp_hybrid_wsl.py" --config "$CONFIG" --apply
    python3 - "$CONFIG" <<'PY'
import json,sys
json.load(open(sys.argv[1], encoding="utf-8"))
print("json-ok")
PY
    echo
    echo "Next: restart OpenCode Lean via your normal WSL launcher, e.g."
    echo "  docker ps --format '{{.Names}}' | grep -i opencode"
    echo "  docker restart <container-name>"
    echo "Then run verify_mcp_hybrid.py inside the container."
    ;;
  *)
    echo "usage: $0 --check|--apply" >&2
    exit 2
    ;;
esac
