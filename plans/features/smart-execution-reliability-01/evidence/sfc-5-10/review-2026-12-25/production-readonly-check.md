# SFC-5-10 independent read-only production config check — 2026-12-25

Read-only SSH to production under existing credentials; no writes, restarts, or configuration changes. Password read from `/workspace/adminbot/deploy-credentials.txt` line 5 into `SSHPASS` env via `sshpass -e`; never printed or stored in outputs.

## Identity

- `git rev-parse HEAD` → `ab2b593493f696f68d4428effcf4dc09876a016c` (matches bundle).
- `systemctl is-active admin_bot` → `active`.

## Effective config (read-only resolver run in production, SELECT-only)

Raw sanitized JSON: `checks/production-readonly-check.txt`.

- Global `bot_settings`: `flags.budgets_enabled=false` (updated 2026-10-25); saved `limits.factcheck_*` = `120/600/24/64/100000/20/32/2/600` (updated 2026-11-27, equal new defaults).
- `chat_profiles`: 4 profiles; relevant overrides only:
  - `-1004482340693`: `flags.budgets_enabled=false`;
  - `-1002661910336`: `flags.budgets_enabled=false`, legacy `limits.factcheck_context_before=50`, `..._after=48` (not S14 resource limits).
  - No numeric S14 budget override in chats.
- Production constants imported: base 120.0, max 600.0, refine 24, total 64, chars 100000, page 20, portion 32, fetches 2, excerpt 600.
- Real resolvers (`ConfigCache._load_all` → `ChatParamsCache` → `budget_gate` → `factcheck_planner.resolve_factcheck_limits`) at scope None and chats `-1004482340693`, `-1002661910336`:
  - `budgets_enabled=false` everywhere (`source=global` for scope None, `source=chat` for both chats);
  - all budget fields `base_seconds/max_seconds/refine_calls/total_queries/search_text_chars/primary_fetches/excerpt_chars` are `null`; structural `page_size=20`, `claim_portion=32` remain active.
- Matches `production-effective-config-2026-12-25.md` independently.
