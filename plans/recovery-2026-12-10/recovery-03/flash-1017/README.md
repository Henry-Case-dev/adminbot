# R3-03-flash — MCP/Chromium multiplication: facade + lifecycle kit

Status: **PASS (staging), NOT applied.** Nothing here restarts, disables or kills
anything; `apply_config.py` writes only when run with `--apply` after authorization.

This kit is complementary to the native kit at `../` (`install-mcp.sh`,
`mcp.servers.staging.jsonc`) and the policy kit at `../R3-03/`. Choose one:
- **Native preferred** when Node/packages can be upgraded: pinned modern releases of
  filesystem/memory/sequential-thinking negotiate 2026-07-28 and pool natively.
- **This kit** when you cannot upgrade (Node 22 vs engines>=24, tool-schema changes,
  air-gapped) or want duckduckgo pooled too: a modern facade makes the **existing**
  legacy servers poolable without changing their versions or tools.

## Root cause (confirmed in the sibling report + independently here)

1. Local MCP is **per-Location (directory)**, not per-session. Each distinct `cwd`
   gets a full set; the two OpenCode roots (`serve :4096`, `serve --service`) each
   build their own set.
2. The native pool only shares **2026-07-28** connections. `pool` defaults false for
   local; even `pool:true` is inert for legacy servers. All current local servers are
   legacy: duckduckgo 2024-11-05; seqthink/filesystem/memory/playwright 2025-11-25
   (`server/discover` → `-32601`). `exa` is 2025-11-25.
3. `protocol:auto` starts a disposable sibling probe with a **5 s** cap. Cold
   `uvx`/`npm` startup (and concurrent `npx -y` `ENOTEMPTY`/exit 217) makes the client
   give up on `server-discover-probe-1`, then send legacy `initialize` on the
   modern-locked connection → `-32022` / “initialize handshake is not accepted”.
   The server answers probe-1 correctly; the client loses it. **Avoid `auto`** for
   browser-use: use `legacy` (confirmed) or pin `2026-07-28` (no 5 s cap, hard fail).
4. Stateful playwright/browser-use must not be pooled (profiles/tabs). One browser per
   Location; it lives until the MCP process dies. Native
   `experimental.location_idle_timeout` (default 60 min) is the designed sweep; no
   periodic restarts.
5. Concurrent `npx -y` across Locations corrupts the shared npm `_npx` cache
   (`ENOTEMPTY`, exit 217) → crashes/reconnects/browser churn. Preinstall once
   (`../install-mcp.sh`) or pass `--mcp-bin-prefix` to this applier.

## What this kit does

1. **Stateless legacy servers** (duckduckgo, sequential-thinking, filesystem, memory)
   run behind `bin/mcp_modern_facade.py`:
   - speaks 2026-07-28 → `pool:true` + fixed `cwd` shares one connection across
     directories (one facade + one backend per OpenCode root, not per directory);
   - answers `server/discover` without starting the backend (disposable negotiation
     costs nothing);
   - strips the reserved `_meta` envelope, adds 2026 cache fields to list results,
     forwards tools/resources/progress;
   - kills its backend group on stdin EOF / SIGTERM; `PR_SET_PDEATHSIG` follows
     the OpenCode process.
2. **Stateful servers** (playwright, browser-use) run behind
   `bin/mcp_lifecycle_wrapper.py`, `pool:false`, no `cwd`, `protocol:legacy`:
   - raw-fd byte forwarding (no buffering stalls);
   - on stdin EOF: close child stdin, 5 s grace, then SIGTERM/SIGKILL the **process
     group** (npm/sh/node/chromium); reaps descendants after leader exit;
   - no idle timer, no restart.
3. `apply_config.py` merges only the six local entries; remote servers, headers,
   `environment`, `timeout`, `disabled`, `codemode` are preserved; backup on apply.
   `--mcp-bin-prefix` rewrites `npx -y <pkg>` to an installed
   `<prefix>/node_modules/.bin/*` when present.

`protocol` for browser-use is `legacy` (confirmed-safe, no probe race). Use
`2026-07-28` only if modern events/skills are needed.

## Apply / rollback

```bash
cd <repo>/plans/recovery-2026-12-10/recovery-03/flash-1017
/usr/bin/python3 apply_config.py --config /etc/opencode/opencode.jsonc --check
# optional: --mcp-bin-prefix /home/node/.local/share/opencode/mcp
/usr/bin/python3 apply_config.py --config /etc/opencode/opencode.jsonc --apply
# then reload/restart OpenCode once at the chosen controlled moment
```

Rollback: restore `/etc/opencode/opencode.jsonc.bak.R3-03.<timestamp>` and reload.
No migration, no product code.

## Verification performed (lab, not production)

- `tests/probe_era.py`: all six servers reproduce the table above (legacy vs
  browser-use modern).
- Facade vs sequential-thinking: discover `["2026-07-28"]`, tools/list with
  `ttlMs`/`cacheScope`, tools/call `resultType:"complete"`, no backend on discover,
  no children after close; legacy-first fallback also works.
- Exact applied commands for all four stateless servers: modern discover, tools
  1/1/14/9, no leftovers.
- Wrapper fake server: echo + group (grandchild) reaped, normal and lingering.
- Wrapper around real `@playwright/mcp`: 25 tools; real Chromium launched via
  `browser_navigate`; 12 descendants; **all gone** after close.
- `tests/snapshot.py`: read-only PSS/cgroup/per-directory snapshot.

## Staging checks after apply

```bash
opencode mcp list
/usr/bin/python3 tests/snapshot.py
ps -eo pid,args | grep mcp_modern_facade     # one per root per stateless server
grep -a "mcp pool ignored" ~/.local/share/opencode/log/opencode.log | tail
```

Open sessions in two directories: expect one facade/backend per root for the four
stateless servers, not one per directory. Close a playwright/browser-use session and
confirm no Chromium from that group survives. `pool:true` applies to local sessions
(`environment.local === true`).

## Risks / limits

- Facade is new code; tested with the four configured servers. Cancellation id
  remapping is not implemented (progress forwarded; cancelled calls finish).
- Applier writes JSON (JSONC comments are not preserved; backup first).
- Two OpenCode roots still get two facades/backends per stateless server; a global
  singleton would need a shared daemon (not added). Unify the runtime separately.
- Stateful servers remain per-Location; the wrapper cleans them when the connection
  closes. An idle session OpenCode keeps open still holds its browser (no idle kill);
  the native 60 min location sweep covers it.
- `duckduckgo` has no modern release; the facade is the only way to pool it. If you
  use the native upgrade path, leave it per-Location.
- `exa` (2025-11-25) cannot pool; `openviking` has an invalid `X-API-Key` (separate
  issue). Remote connections have no child processes.
- No cgroup memory limit was added (`memory.max=max`); this removes the multiplication
  mechanism rather than capping it.
- Node 22.24 vs `@modelcontextprotocol/server-*` 2.x engines>=24: the native upgrade
  needs verification before rollout; this facade path avoids that dependency.
