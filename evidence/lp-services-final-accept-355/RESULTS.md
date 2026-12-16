# RESULTS — LP-FINAL-ACCEPT-355-RECHECK-01 (delta acceptance 2.58.355)

Exact product `04a1bab1a3189611273501ade366fe0a0cafef1f` / tree
`950ab9f791ce91a0b3d92ba6cebc0c73d014b251`; deployed ref
`d41a2922981147a808890fb1bec5e9128fe4cc87` / tree
`7972f2d4295a0cf2f50b2ca35feaa1155051e1d0`. Product candidate diff against
deployed ref outside `evidence/` is empty; worktree product diff against
`04a1bab1` outside evidence is empty.

## 1. Fresh exact-2.58.355 probes

- Image delivery probe (simulated external image boundary §5.1, real catalog/
  payment/order/worker/credits/artifact/delivery): **26/26 PASS**
  (`checks/image-delivery-probe.json`).
- `personality_vote` → `BotPersonaPort` → `bot_persona` → Writer persona
  block → expiry restore: **10/10 PASS** (`checks/vote-persona-probe.json`).
- No paid LLM/image/Stars calls: **0**.

## 2. Fresh exact-2.58.355 focused pytest

| Slice | Result | Log |
|---|---:|---|
| `test_sqlite_write_gate.py` + `test_shop_writegate_offload_2_58_355.py` | **9 passed, 0 failed** | `logs/pytest-writegate.txt` |
| shop panel / window lifecycle / sweep focused (12 files) | **181 passed, 0 failed** | `logs/pytest-shop-panel-focused.txt` |
| hotfix/systemic moderation focused (6 files) | **158 passed, 0 failed** | `logs/pytest-moderation-focused.txt` |
| affected shop/durable/sqlite contention smoke (5 files) | **130 passed, 0 failed** | `logs/pytest-affected-smoke.txt` |
| version/schema/prompt audit focused (5 targets) | **141 passed, 0 failed** | `logs/pytest-version-schema-prompt.txt` |
| **Итого focused fresh** | **619 passed, 0 failed** | — |
| `test_round1025_f8_registry.py` full | **20 passed, 9 failed** — known base-identical catalog/screen-map baseline drift, not introduced by hotfix | `logs/pytest-f8-registry.txt` |

Static/version check: `APP_VERSION=2.58.355`, schema global 65 / shop 56 /
votes 55, factory `1ade908a92cc`, `seal_integrity {}`, audit
`405/96/94/2/0`; `SYNCGateEventLoopBlockedError` present; sweep
`asyncio.to_thread`/`_sessions_call` present (`checks/version-import-smoke.txt`
and production static snapshot). No new schema/DDL, no prompt/Law14 changes.

Prior exact-2.58.354 matrix and real-model/visual evidence are reused only for
unchanged contracts; equivalence/delta mapping is in `DELTA.md` and
`reuse/prior-evidence-equivalence.md`.

## 3. Read-only production exact-2.58.355 (captured 14:48:42Z)

`production/readonly-check.json` — **44/44 production checks true**:

- **Identity/process:** git HEAD `d41a2922981147a808890fb1bec5e9128fe4cc87`,
  branch `hotfix/2.58.355-shop-writegate-offload`, tree
  `7972f2d4295a0cf2f50b2ca35feaa1155051e1d0`; manifest deployed at
  `14:21:50.732747Z` version `2.58.355`; systemd active/running, MainPID
  **615488**, NRestarts **0**, ExecMainStatus 0, one `/var/www/admin_bot/bot.py`
  process; health `http://127.0.0.1:8000/healthz` **HTTP 200**,
  `{"status":"ok","version":"2.58.355"}`.
- **Since restart 14:22:31Z:** 2330 journal lines; counts
  `SyncGateEventLoopBlockedError=0`, `loop_lag | lag_ms=0`,
  `database is locked=0`, `window cleanup failed=0`, `APINet=0`; one startup
  `[loop_lag] watchdog started` INFO line; two background
  `services.anticliche_worker` Wikipedia/source errors (pre-existing/unrelated,
  not writegate/lock/lag/APINet). Snapshot at 14:48:42Z is 26m11s after start
  (>5 × 300s shop sweeps) with health still 200 and no lag/lock/deadlock.
- **Schema/state preserved:** user_version 65 / schema_migrations 54 max 65 /
  mca_incidents 23 columns + job_evidence_json / 171 tables, 308 indexes,
  6 triggers / shop 56 / votes 55; shop_runtime_cursors present; votes 47,
  orders 87 (38 cancelled/49 delivered; 43 admin_bypass/44 zero_price),
  ballots 98; vote `235506ab…` executed/reconciled:ban:479167456; order
  `ad403a76…` delivered v9/admin_bypass/no charge; effect ban applied/receipt
  reconciled; guard directive `md1_aa77ae9b…` active with
  `moderation_target_join`; clarification message 1284945 exactly once;
  ballots 23 = `[0]=12,[1]=10,[]=1`, max_updated_at=1797379012, old SHA
  reproduced; active directives 2, claims held 3/released 9, paused jobs 9,
  moderation_rules 0, shop_ledger 0.
- **Raw Telegram read-only:** target 479167456 → `ChatMemberBanned`,
  status `kicked`, `until_date` epoch **0** (`1970-01-01T00:00:00Z`).
- **Fresh backup / disk:** canonical `backups/local_database_current.db`
  manifest status `verified`, `integrity_check=ok`, `user_version=65`,
  created `14:20:32.800538Z`; independently computed full SHA-256 matches
  `6a1d77de0b29d0445a09a7d44150ab40ebae0152a83fcfb6bc4ce379667b682f`
  (prefix `6a1d77de`), size `13,093,765,120` bytes matches manifest and stat;
  exactly **one** full `.db` copy; disk available
  `55,311,536,128` bytes (~51.51 GiB; 42.5% used; df Avail ≈54.0 GiB).
- **Settings read-only PG:** bot_settings 589, chat_profiles 4 (4 with
  params), param_permissions 1, max updated_at `12:53:14.078192Z` (same
  preserved state as 2.58.354; read-only transaction).
- No production mutations; no secrets printed/stored.

## 4. Live gateway

`python3 -m tools.telegram_e2e.gateway_cli --mode local status` → **exit 5**,
`network_unavailable` / `runner_unreachable` (`live/telegram-gateway-status.txt`).
Live Telegram actions, real Stars/image provider, official client and real
user-profile mutation were not executed; honest platform gap remains.
