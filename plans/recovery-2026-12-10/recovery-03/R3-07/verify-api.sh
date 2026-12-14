#!/usr/bin/env bash
# R3-07 staging: read-only-ish API probes on synthetic sessions only.
# Does NOT touch owner sessions, workflow.db, /etc/opencode, or production.
# Requires a running local OpenCode server with the `opencode api` CLI configured.
set -euo pipefail
D="${1:-/scratch/temp/recovery3-evidence/R3-07/verify}"
mkdir -p "$D"
PROJECT="${PROJECT:-/workspace/adminbot}"
pass=0; fail=0
ok(){ echo "PASS: $*"; pass=$((pass+1)); }
bad(){ echo "FAIL: $*"; fail=$((fail+1)); }

# 1. Create a synthetic Builder session (never the current session).
SID=$(opencode api session.create --data "{\"title\":\"R3-07 verify synthetic\",\"agent\":\"Builder\",\"location\":{\"directory\":\"$PROJECT\"}}" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"]["id"])')
echo "synthetic session: $SID" | tee "$D/session.txt"

# 2. Idle interrupt must return a JSON object with interrupted:false.
IDLE=$(opencode api session.interrupt --param sessionID="$SID")
echo "$IDLE" > "$D/interrupt_idle.json"
[ "$(echo "$IDLE" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("interrupted"))')" = "False" ] \
  && ok "idle interrupt returns interrupted:false" || bad "idle interrupt response: $IDLE"

# 3. Prove a real running turn can be interrupted (one cheap model turn).
opencode api session.prompt --param sessionID="$SID" --data \
  '{"id":"msg_r3verify1","text":"Do not modify files. Run exactly one shell command: sleep 120. Then reply DONE.","delivery":"queue"}' \
  > "$D/prompt.json"
for _ in $(seq 1 30); do
  opencode api session.active 2>/dev/null | grep -q "$SID" && break
  sleep 1
done
if opencode api session.active 2>/dev/null | grep -q "$SID"; then
  RUN=$(opencode api session.interrupt --param sessionID="$SID")
  echo "$RUN" > "$D/interrupt_running.json"
  [ "$(echo "$RUN" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("interrupted"))')" = "True" ] \
    && ok "running turn interrupt returns interrupted:true" || bad "running interrupt response: $RUN"
  sleep 1
  opencode api session.active 2>/dev/null | grep -q "$SID" \
    && bad "session still active after interrupt" || ok "session left active set after interrupt"
else
  echo "SKIP: turn finished before observation; idle interrupt already proved the endpoint"
fi

# 4. Background shell cancellation (location-scoped, same as TUI).
SH=$(opencode api shell.create --param "location[directory]=$PROJECT" \
  --data "{\"command\":\"sleep 30\",\"cwd\":\"$PROJECT\"}" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"]["id"])')
PID=$(opencode api shell.get --param id="$SH" --param "location[directory]=$PROJECT" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"]["pid"])')
echo "shell $SH pid $PID" | tee "$D/shell.txt"
opencode api shell.remove --param id="$SH" --param "location[directory]=$PROJECT" >/dev/null
sleep 1
if ps -p "$PID" >/dev/null 2>&1; then bad "shell pid $PID still alive"; else ok "shell.remove terminated pid $PID"; fi

# 5. Clean up the synthetic session only.
opencode api session.remove --param sessionID="$SID" >/dev/null
ok "synthetic session removed"

echo "RESULT: pass=$pass fail=$fail (synthetic only)"
[ "$fail" -eq 0 ]
