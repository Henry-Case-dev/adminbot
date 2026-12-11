# Location / MCP lifecycle runbook (R3-03 staging)

## Normal lifecycle (no action)

- A **Location** is a project directory (plus workspace). Each Location owns its own MCP
  client stack. Local MCP servers start once per Location unless pooled.
- Idle Locations are unloaded after `experimental.location_idle_timeout` (default `60 minutes`).
  Unloading stops that Location's MCP connections, local server processes and Chromium.
- A Location is **kept** while a session is executing, a background job runs, or a terminal /
  client socket retains it. This is by design; do not shorten it to "fix" load.
- A pooled server is ref-counted: first Location starts it, last release stops it.
- Do **not** add cron/systemd restarts of MCP servers. Do **not** set
  `location_idle_timeout: false` (that makes the leak unbounded).

## Manual eviction (exceptional, audited)

Only for a Location that is stuck loaded with no owner. The server exposes:

```http
GET    /api/debug/location                      # list loaded Locations
DELETE /api/debug/location?location[directory]=<abs path>   # 204; disposes cached services
```

Before evicting, verify all of:

1. No running/queued session in that directory (`GET /api/session/active`, DB `session_v2`
   rows with `time_busy` set and `time_idle` null).
2. No background job / subagent owned there.
3. No terminal or client MCP socket retaining the Location.
4. It is not the directory of the current task.

Eviction disposes the Location's services; its next use boots them fresh. Never evict a
Location with active work. Do not script this as a periodic sweeper.

## Apply/rollback (controlled window)

Apply only after owner approval, with no active subagents:

1. `bash install-mcp.sh` (installs pinned packages; does not touch config).
2. Back up `/etc/opencode/opencode.jsonc` (mode 0600; never commit it).
3. Merge `mcp.servers.staging.jsonc` into the live `mcp.servers`, preserving the live
   `headers` values for context7/exa/openviking (they are intentionally absent from staging).
4. Restart OpenCode **once** (normal service restart; not a periodic mechanism).
5. Run `OPENCODE_PASSWORD=... python3 verify_mcp.py`.
6. Check `/api/mcp` per loaded Location: `browseruse` connected, no `-32022`, and one
   process each for filesystem/memory/sequential-thinking.
7. Watch memory/process count for one normal work cycle; confirm pooled servers stay at one
   process and browsers only exist in Locations that used browser tools.

Rollback: restore the backed-up config and restart once. No data migration is involved.

## Expected signals after apply

- No `mcp pool ignored: server speaks an older protocol` for filesystem/memory/seqthink
  (exa may still be legacy but with `protocol:"legacy"` no probe is made).
- No `initialize handshake is not accepted` / `-32022` for browseruse.
- No `npm error ENOTEMPTY` and no `MCP server process exited with code 217`.
- `location services evicted` may appear after 60 idle minutes; count alone is not a defect.
