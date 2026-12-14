#!/usr/bin/env bash
# Reproduce the independent non-authoring executor run for
# OWNER-LIMITS-REMOVAL-01 rendered admin L1 copy.
#
# Two fresh isolated stands (one per engine, same product code), then:
#   1. Playwright 320x568 / 390x844 / 1280x800 (empty + save + reload/reopen)
#   2. Browser Use (browser-use Browser('chromium'), browser-harness CDP)
#      320x568 / 390x844 / 1280x800 (empty + save + reload/reopen)
#
# All state lives under LIMITS_EXEC_RUN_ROOT (throw-away). No product file is
# modified. The stand replaces only the external PostgreSQL settings/roles
# store and the Telegram chat-directory reads; see admin_stand.py.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="$(dirname "$HERE")"
WT="${LIMITS_EXEC_WORKTREE:-$(git -C "$HERE" rev-parse --show-toplevel)}"
ROOT="${LIMITS_EXEC_RUN_ROOT:?set LIMITS_EXEC_RUN_ROOT to a throw-away directory}"
PW_PY="${LIMITS_EXEC_PW_PYTHON:-/scratch/oc-abvenv312/bin/python}"
BU_PY="${LIMITS_EXEC_BU_PYTHON:-/tmp/buvenv/bin/python}"
PW_BROWSERS="${PLAYWRIGHT_BROWSERS_PATH:-/scratch/cache/xdg/ms-playwright}"
PORT_PW="${LIMITS_EXEC_PORT_PW:-47841}"
PORT_BU="${LIMITS_EXEC_PORT_BU:-47842}"

mkdir -p "$ROOT"
cd "$WT"

ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
log() { echo "[$(ts)] $*"; }

PIDS=()
cleanup() {
  for pid in "${PIDS[@]:-}"; do
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      log "stopping stand pid=$pid"
      kill "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
}
trap cleanup EXIT

wait_health() {
  local url="$1" i
  for i in $(seq 1 60); do
    if curl -fsS -m 2 "$url/__stand__/health" >/dev/null 2>&1; then
      log "stand healthy: $url"
      return 0
    fi
    sleep 0.5
  done
  log "stand did not become healthy: $url"
  return 1
}

start_stand() {
  local root="$1" port="$2" label="$3"
  mkdir -p "$root"
  log "start stand $label root=$root port=$port"
  ADMINBOT_SKIP_DOTENV=1 "$PW_PY" "$HERE/admin_stand.py" \
    --worktree "$WT" --root "$root" --port "$port" \
    > "$root/stand.log" 2>&1 &
  local pid=$!
  PIDS+=("$pid")
  echo "$pid" > "$root/stand.pid"
  wait_health "http://127.0.0.1:$port"
}

stop_stand() {
  local pid="$1" label="$2"
  log "stop stand $label pid=$pid"
  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}

log "executor=OWNER-LIMITS-REMOVAL-01 independent non-authoring executor"
log "session=ses_d8b2e2959ffe1D9OWqbZ6k7g9c"
log "worktree=$WT"
log "HEAD=$(git rev-parse HEAD) tree=$(git rev-parse HEAD^{tree})"
log "candidate_code=1cd61431c689cf4898e33f87d428f72f04c12b70 tree=$(git rev-parse '1cd61431^{tree}')"
log "base=74fcbadcfcdce7e44f12365b5391d519288b764e"
log "pw_python=$PW_PY ($("$PW_PY" -V 2>&1))"
log "bu_python=$BU_PY ($("$BU_PY" -V 2>&1))"
log "playwright_browsers=$PW_BROWSERS"
log "chromium_system=$((/usr/bin/chromium --version) 2>/dev/null || echo missing)"

# Fresh artifacts for this run.
rm -f "$OUT"/png/pw-*.png "$OUT"/png/bu-*.png
rm -f "$OUT"/json/playwright-result.json "$OUT"/json/browseruse-result.json \
      "$OUT"/json/expected-server.json

# ── 1. Playwright against a fresh stand ────────────────────────────────
start_stand "$ROOT/stand-pw" "$PORT_PW" "pw"
PW_PID="$(cat "$ROOT/stand-pw/stand.pid")"
log "command: PLAYWRIGHT_BROWSERS_PATH=$PW_BROWSERS LIMITS_EXEC_META=$ROOT/stand-pw/executor_meta.json LIMITS_EXEC_BASE=http://127.0.0.1:$PORT_PW $PW_PY $HERE/pw_check.py"
set +e
PLAYWRIGHT_BROWSERS_PATH="$PW_BROWSERS" \
LIMITS_EXEC_META="$ROOT/stand-pw/executor_meta.json" \
LIMITS_EXEC_BASE="http://127.0.0.1:$PORT_PW" \
  "$PW_PY" "$HERE/pw_check.py" 2>&1 | tee "$OUT/raw/playwright-run.log"
PW_RC="${PIPESTATUS[0]}"
set -e
log "playwright_exit=$PW_RC"
stop_stand "$PW_PID" "pw"

# ── 2. Browser Use against a fresh stand ───────────────────────────────
start_stand "$ROOT/stand-bu" "$PORT_BU" "bu"
BU_PID="$(cat "$ROOT/stand-bu/stand.pid")"
log "command: LIMITS_EXEC_META=$ROOT/stand-bu/executor_meta.json LIMITS_EXEC_BASE=http://127.0.0.1:$PORT_BU LIMITS_EXEC_BU_PROFILE=$ROOT/bu-profile $BU_PY $HERE/bu_check.py"
set +e
LIMITS_EXEC_META="$ROOT/stand-bu/executor_meta.json" \
LIMITS_EXEC_BASE="http://127.0.0.1:$PORT_BU" \
LIMITS_EXEC_BU_PROFILE="$ROOT/bu-profile" \
  "$BU_PY" "$HERE/bu_check.py" 2>&1 | tee "$OUT/raw/browseruse-run.log"
BU_RC="${PIPESTATUS[0]}"
set -e
log "browseruse_exit=$BU_RC"
stop_stand "$BU_PID" "bu"

# ── 3. Versions log and sanitized stand metadata ───────────────────────
{
  log "python_pw=$("$PW_PY" -V 2>&1)"
  log "python_bu=$("$BU_PY" -V 2>&1)"
  log "playwright=$("$PW_PY" -c 'import importlib.metadata as m;print(m.version("playwright"))' 2>&1)"
  log "browser_use=$("$BU_PY" -c 'import importlib.metadata as m;print(m.version("browser-use"))' 2>&1)"
  log "browser_harness=$("$BU_PY" -c 'import importlib.metadata as m;print(m.version("browser-harness"))' 2>&1)"
  log "playwright_chromium=$("$PW_PY" - <<'PY' 2>&1
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    print(p.chromium.executable_path)
PY
)"
  log "system_chromium=$(/usr/bin/chromium --version 2>&1)"
  log "uname=$(uname -a)"
} > "$OUT/raw/tool-versions.log" 2>&1

"$PW_PY" - "$ROOT" "$OUT/json/stand-meta.json" <<'PY'
import json, sys
from datetime import datetime, timezone
root, dest = sys.argv[1], sys.argv[2]
runs = {}
for label in ("pw", "bu"):
    meta = json.load(open(f"{root}/stand-{label}/executor_meta.json"))
    meta.pop("init_data_owner", None)
    runs[label] = meta
data = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "executor_session": "ses_d8b2e2959ffe1D9OWqbZ6k7g9c",
    "executor_role": "independent non-authoring test executor "
                     "(OWNER-LIMITS-REMOVAL-01)",
    "candidate_code_commit": "1cd61431c689cf4898e33f87d428f72f04c12b70",
    "base_commit": "74fcbadcfcdce7e44f12365b5391d519288b764e",
    "runs": runs,
    "note": "Throw-away signed initData, the stand bot token and the RAM "
            "settings store were intentionally omitted; every state lived "
            "under the throw-away run root. No production DB/network/"
            "Telegram/Stars was used.",
}
open(dest, "w", encoding="utf-8").write(
    json.dumps(data, ensure_ascii=False, indent=2))
print(dest)
PY
log "stand_meta_written=$OUT/json/stand-meta.json"

log "done pw_exit=$PW_RC bu_exit=$BU_RC"
if [ "$PW_RC" -ne 0 ] || [ "$BU_RC" -ne 0 ]; then
  exit 1
fi
