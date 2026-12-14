# R3-03 staging kit — MCP proliferation root cause and fix

Status: **prepared, NOT applied**. No `/etc/opencode` change, no process restart, no product/queue change.
Evidence: `/scratch/temp/recovery3-evidence/R3-03/REPORT.md`.
Lab: `/scratch/temp/recovery-lab/R3-03/`.

## Files

| file | purpose |
| --- | --- |
| `mcp.servers.staging.jsonc` | Proposed `mcp.servers` block. Merge by hand; **do not copy remote `headers` into Git** — keep the live values from `/etc/opencode/opencode.jsonc`. |
| `install-mcp.sh` | Installs pinned MCP packages once under `MCP_PREFIX` (default `/home/node/.local/share/opencode/mcp`), so Locations no longer run concurrent `npx -y`. |
| `verify_mcp.py` | Post-change verifier: per-Location MCP status, pooled-process invariants, chromium/PSS, log signals. |
| `reproduce_protocol_race.py` | Lab reproduction of the browser-use `-32022` race (private child processes; stops them). |
| `patches/README.md` | Upstream fix proposal for the SDK probe-fallback race. |
| `RUNBOOK-apply-rollback.md` | Controlled apply/rollback runbook, including location lifecycle. |

## What the change does

1. **Pool three stateless servers.** `@modelcontextprotocol/server-filesystem@2.4.2`,
   `server-memory@2.2.3`, `server-sequential-thinking@2.2.1` were verified in the lab to
   negotiate `2026-07-28`. With `"pool": true`, `"cwd": "/workspace"` and a fixed command,
   all Locations on the host share one process; the last holder closes it.
2. **Protocol pins** (verified against the installed servers):
   - `browseruse` → `2026-07-28` (server is modern-only).
   - `playwright` → `legacy` (server speaks `2025-11-25` only; 25 tools).
   - `exa` → `legacy` (server speaks `2025-11-25`).
   - old `duckduckgo` remains legacy and cannot be pooled (no modern release).
3. **Playwright/browser-use stay unpooled.** They keep one isolated process/browser per
   Location (`--isolated` / browser-use temp profile). Pooling them would share cookies,
   tabs and profiles across projects.
4. **Review before apply.** These are newer major versions: filesystem tool count
   changes 14 → 16 (additive) and schemas may differ. Run `verify_mcp.py` and spot-check
   tool calls after the controlled restart.
5. **No periodic restarts and no MCP disabled.** Lifecycle is the existing 60-minute
   Location idle sweep plus ref-counted pool release.

## Residual after the change (honest)

- `duckduckgo` remains one process per Location (~48 MB PSS each) because no
  modern-protocol release exists. Replacing it with a modern search MCP is a separate
  product decision.
- `openviking` still fails DNS (`getaddrinfo EAI_AGAIN`), unrelated to this task.
- Playwright/browser-use still cost one browser per Location that actually uses browser
  tools. Run browser work in one owning Location; do not pool stateful browsers.
- Two server processes (`serve --port 4096` and `serve --service`) each keep their own
  Location set. This doubles the baseline for shared directories; unifying them is a
  deployment decision, not part of this patch.
