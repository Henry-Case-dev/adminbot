# recovery-03 staging — index

Two complementary, **not applied** kits for the same root cause. Read the shared
report first: `/scratch/temp/recovery3-evidence/R3-03/REPORT.md` (plus
`REPORT-R3-03-flash.md` for the independent facade/lifecycle run).

| kit | path | what it is |
| --- | --- | --- |
| Native upgrade | `README-R3-03.md`, `install-mcp.sh`, `mcp.servers.staging.jsonc`, `verify_mcp.py`, `reproduce_protocol_race.py`, `RUNBOOK-apply-rollback.md` | Pin modern releases of filesystem/memory/sequential-thinking, then use the native `pool`; protocol pins; preinstall to stop `npx -y` ENOTEMPTY races. |
| Native policy / ops | `R3-03/` | Merge-patch policy (legacy pins, pool policy), `apply_mcp_policy.py`, and the **one-runtime** ops requirement. |
| Facade + lifecycle | `flash-1017/` | No package upgrade: a modern 2026-07-28 facade makes the existing legacy stateless servers poolable (including duckduckgo); a lifecycle wrapper guarantees stateful process-group teardown (tested with real Chromium). |

Choose:
- **Native** when Node/packages can be upgraded (note: Node here is 22.24; the 2.x
  `@modelcontextprotocol/server-*` packages declare engines >=24 — verify first).
- **Facade** when upgrades are not acceptable or duckduckgo must also be pooled.
- In both: stateful playwright/browser-use stay `pool:false`; no periodic restarts;
  unify the two OpenCode runtimes separately (`R3-03/ops-single-runtime.md`).
