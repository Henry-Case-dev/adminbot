# R3-03 rollback

The patch changes only `/etc/opencode/opencode.jsonc` and adds files under
`plans/recovery-2026-12-10/recovery-03/`. There is no database migration, no product code change,
no media change.

## While staging

1. Locate the backup printed by the applier:
   `/etc/opencode/opencode.jsonc.bak.R3-03.<timestamp>`
2. Restore it:
   ```bash
   cp -a /etc/opencode/opencode.jsonc.bak.R3-03.<timestamp> /etc/opencode/opencode.jsonc
   ```
3. Reload/restart OpenCode at the chosen controlled moment.
4. Verify:
   ```bash
   opencode mcp list
   /usr/bin/python3 plans/recovery-2026-12-10/recovery-03/tests/snapshot.py
   ```
   Remotes must still be present; the six local servers return to their original
   commands.

## Emergency containment (only if the new topology itself causes a regression)

The applier is reversible without touching product code. If only one server is
misbehaving, revert that server's entry from the backup rather than disabling
the whole MCP set. Do not disable MCP servers to hide a defect; capture
`opencode.log`, `tests/snapshot.py` output and the failing command first.

## Evidence to keep

- the backup file (rollback material),
- the apply output (changed field summary, no secrets),
- `tests/snapshot.py` before/after,
- the relevant `opencode.log` lines (redact credentials; never paste headers).
