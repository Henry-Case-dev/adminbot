# SFC-5-10 — production effective config (read-only), 2026-12-25

Production facts were read read-only from `root@192.255.209.205` / `/var/www/admin_bot`
using the authorized SSH credential from `deploy-credentials.txt` line 5 via
`sshpass -e` (password never printed/stored). No writes, restarts, settings
changes or production modifications were made.

## Production identity observed

- `git rev-parse HEAD` -> `ab2b593493f696f68d4428effcf4dc09876a016c`
  (matches `evidence/release-2.58.389-vmq/DEPLOY_FINAL.md`: deployed product
  2.58.389, branch `release/2.58.389-final`, deployed 2026-12-25T00:28:51Z).
- `systemctl is-active admin_bot` -> `active`.
- `main`/running process visible: `/var/www/admin_bot/venv/bin/python
  /var/www/admin_bot/bot.py`.
- Local worktree product base is the same commit
  `ab2b593493f696f68d4428effcf4dc09876a016c`; HEAD `58faeb54c` only adds
  `evidence/release-2.58.389-vmq/DEPLOY_FINAL.md` (and the copied untracked
  requirement maps).

## Code provenance (production bytes == worktree bytes)

Read-only sha256 of the owning production source files matched the local
worktree exactly (S14 implementation preserved in 2.58.389; code candidate
`0e4a144db476a1535ae3a2b79a7cce30354ad866` is an ancestor of deployed
`ab2b593493f696f68d4428effcf4dc09876a016c`):

| file | sha256 (production == local HEAD) |
|---|---|
| `services/factcheck_planner.py` | `2f18c012a7a1e5e80b51fc54381c1de965772d58685f6e7783c3151398eeb294` |
| `services/budget_gate.py` | `9f62aa9b89ece4a9836d8e684048fd2569b3fda601a650abbc930c889ef17d6c` |
| `services/worker_settings.py` | `38c2b55f76be56f4c768bb888a63ffa59713782d0d1f7aedea2515f7c1960750` |
| `services/chat_params.py` | `954226f9e6f843615ce284d879d88205d806409297a8e904dd6aee26f164a7b3` |
| `services/param_catalog.py` | `1e57c8d12543b1e3940ef5f8e9ea51f9bf026f1e5f40abfa1391d06edcf19334` |
| `services/factcheck_service.py` | `c78ad18d0301cc0f43e239469bbedd38870e0d2edd7fdd6359e139b7a09fbfee` |
| `services/factcheck_orchestrator.py` | `d0e64d0baeb55a265da9caf7d4b6ca3b32c942ca46d66debf9b2ce3caf5c286e` |

Production constants imported from `services/factcheck_planner.py`:
`FACTCHECK_BUDGET_SECONDS=120.0`, `..._MAX=600.0`, `REFINE_CALLS=24`,
`QUERIES_TOTAL=64`, `SEARCH_TEXT_CHARS=100000`, `PAGE_SIZE=20`,
`CLAIM_PORTION=32`, `PRIMARY_FETCHES=2`, `EXCERPT_CHARS=600`.
Production `settings.BUDGETS_ENABLED` env/factory default = `True`.

## Production storage facts (only relevant keys; no secrets)

Command pattern (read-only Python via SSH stdin; imports the production app
configuration layer, calls `PgDatabase.connect()` only — no `init()`, no DDL,
no writes):

```bash
PASS=$(sed -n '5s/^[^:]*: //p' deploy-credentials.txt)
SSHPASS="$PASS" sshpass -e ssh -o StrictHostKeyChecking=yes \
  -o UserKnownHostsFile=/home/node/.ssh/known_hosts \
  -o PubkeyAuthentication=no -o PreferredAuthentications=password \
  -o ConnectTimeout=10 root@192.255.209.205 \
  'cd /var/www/admin_bot && venv/bin/python -' <<'PY'
# SELECT-only: bot_settings relevant keys, chat_profiles relevant overrides,
# then real ConfigCache/ChatParamsCache/budget_gate/resolve_factcheck_limits
PY
```

### `bot_settings` relevant rows (global layer)

`flags.budgets_enabled = false` (category `flags`, updated
`2026-10-25 06:13:07.439995+00:00`).

All nine S14 `limits.factcheck_*` keys are saved globally with the new factory
values (seeded/materialized `2026-11-27 21:48:55Z`):

| key | saved global value | source observed |
|---|---:|---|
| `limits.factcheck_retrieval_seconds` | `120.0` | global |
| `limits.factcheck_retrieval_seconds_max` | `600.0` | global |
| `limits.factcheck_refine_calls` | `24` | global |
| `limits.factcheck_max_queries_total` | `64` | global |
| `limits.factcheck_search_text_chars` | `100000` | global |
| `limits.factcheck_page_size` | `20` | global |
| `limits.factcheck_claim_portion` | `32` | global |
| `limits.factcheck_primary_fetches` | `2` | global |
| `limits.factcheck_excerpt_chars` | `600` | global |

Also present but unrelated to the S14 resource contract (left untouched):
`limits.factcheck_context_after=6`, `limits.factcheck_context_before=6`,
`limits.factcheck_context_messages=6`, `limits.factcheck_cooldown_seconds=300.0`,
`limits.factcheck_max_symbols=8000`.

### `chat_profiles` matching overrides (4 profiles total)

Only two chats contain any relevant override; neither has any numeric
`limits.factcheck_*` budget override:

- chat `-1004482340693`: `overrides.flags.budgets_enabled = false`
- chat `-1002661910336`: `overrides.flags.budgets_enabled = false`,
  `overrides.limits.factcheck_context_before = 50`,
  `overrides.limits.factcheck_context_after = 48` (legacy context keys, not
  S14 resource limits)

No temporary `param_overrides` holders referencing these keys were found
(`non_override_holder_hits = []`).

## Effective resolution through production resolvers

Ran production `ConfigCache._load_all()` (SELECT-only), `hot_config.set_config_cache`,
`chat_params.set_chat_params_cache`, `budget_gate.resolve_budgets`,
`factcheck_planner.resolve_factcheck_limits`, and
`worker_settings.resolve_setting_with_source` for scope `None` (global) and
both relevant chats:

- scope `None`: `budget_state = {budgets_enabled: false, source: global,
  stale: false, known: true}`;
  `FactcheckLimits = {budgets_enabled: false, budget_source: global,
  base_seconds: null, max_seconds: null, refine_calls: null,
  total_queries: null, search_text_chars: null, primary_fetches: null,
  excerpt_chars: null, page_size: 20, claim_portion: 32}`;
  limit sources `global` for all saved limits; `flags.budgets_enabled` source
  `global`.
- scope `-1004482340693`: `budget_state = {budgets_enabled: false,
  source: chat, ...}`; same OFF `FactcheckLimits` (all budget fields `null`,
  structural `page_size=20`, `claim_portion=32`); limit sources `global`,
  flag source `chat`.
- scope `-1002661910336`: same as above (`budget_state.budgets_enabled=false`,
  source `chat`; all budget fields `null`, structural 20/32).
- `worker_settings.resolve_setting_with_source` for every key returned
  `source=global` (flags false; saved limits values as table above).
- `param_catalog.effective_meta(..., budgets_enabled=False)`: all nine
  `limits.factcheck_*` budget keys -> `status=inactive`, reason
  `Главный тумблер бюджетов выключен: лимит фактчека не применяется.`;
  structural `page_size` and `claim_portion` -> `status=active`.

## Conclusion for SFC-5-10

- Effective `flags.budgets_enabled` is **OFF** everywhere observed in
  production (global false; every chat either inherits global false or has an
  explicit false override).
- Production does have saved numeric global `limits.factcheck_*` values, and
  the production resolver returns the saved values with `source=global` but
  **null budget fields / no enforcement** while effective OFF. Structural
  `page_size=20`, `claim_portion=32` remain active (by contract, not budgets).
- Production saved S14 values currently equal the new factory defaults
  (materialized 2026-11-27); production does not contain a distinct older
  numeric saved budget. That saved-old-budget-under-OFF transition is proven
  in `real-path-simulation-2026-12-25.md` (real storage + real resolvers +
  standard `run_retrieval` path), alongside the production effective-config
  fact above.
- No production runtime/live Telegram/paid/LLM call was made; this is
  read-only production configuration verification + isolated simulation per
  owner directive 2026-12-24 (Law 15).
