# RESULTS — LP-SERVICES-FINAL-ACCEPT-354

Точный кандидат: `c14067c2da9160f0bd863d94dc60af9224dfd406`
(tree `ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d`, **2.58.354**).
Deployed ref: `eb41c177e16c5b638bfdd4fa3f2642e5244d4659`
(tree `46f795381cd55fcb8a96eb4158342357d1053845`, product diff vs candidate
вне evidence пуст).

## Exact-candidate functional checks

| Проверка | Результат | Лог/файл |
|---|---|---|
| Image delivery probe (26 checks) | **26/26 PASS** | `checks/image-delivery-probe.json/.log` |
| Vote → BotPersonaPort → Writer persona probe (10 checks) | **10/10 PASS** | `checks/vote-persona-probe.json/.log` |
| Combined seams harness | **93/93 PASS** | `checks/combined-seams.json/.log` |
| Deterministic acceptance harness | **150/150 PASS** | `checks/deterministic-acceptance.json/.log` |
| Personality lifecycle (5 files) | **176 passed** | `logs/pytest-personality-lifecycle.txt` |
| Votes services broad (11 files) | **221 passed** | `logs/pytest-votes-services.txt` |
| Auction/refund/financial/dynamic panel (15 files) | **121 passed** | `logs/pytest-auction-refund-financial.txt` |
| Avatar/web (3 files) | **153 passed** | `logs/pytest-avatar-web.txt` |
| Image/commercial clean (4 files; excludes stale law13 test) | **220 passed** | `logs/pytest-image-commercial-clean.txt` |
| Image/commercial combined (5 files, incl. stale law13) | 231 passed, **3 failed** | `logs/pytest-image-commercial.txt` |
| Commercial law13 isolated | 11 passed, **3 failed** | `logs/pytest-commercial-law13.txt` |
| Owner-free stale isolated | 41 passed, **1 failed** | `logs/pytest-ownerfree-stale.txt` |
| Tasks/durable/universal/tasks calendar/etc (12 files) | **248 passed** | `logs/pytest-tasks-durable.txt` |
| Price/owner-free/tariff clean (6 files) | **116 passed** | `logs/pytest-price-ownerfree-tariff-clean.txt` |
| Tariff/inheritance/commercial (6 files) | **90 passed** | `logs/pytest-tariff-inheritance-commercial.txt` |
| Panel/natural/tariffs/moderation intake (7 files) | **274 passed** | `logs/pytest-panel-natural-tariffs.txt` |
| Systemic moderation/membership + hotfix + vote self-close + vote integrity + T01 (5 files) | **95 passed** | `logs/pytest-systemic-hotfix-vote.txt` |
| Named key actual-effect tests (`-v`, 35 selected) | **35 passed** | `logs/pytest-key-services-named.txt` |
| Prompt audit + schema integration | **14 passed** (12 audit + 2 schema) | `logs/pytest-prompt-audit-schema.txt` |
| Version/import smoke | **2.58.354 / declared 2.58.354 / migration 65 / shop 56 / votes 55 / factory 1ade908a92cc / seal {} / audit 405/96/94/2/0** | `checks/version-import-smoke.txt` |
| JS `node --check web/app.js` / compileall / `git diff --check` | **NODE_CHECK_OK / exit 0 / exit 0** | `checks/compile-node-diff.log` |

## Честные failed / drift и сравнение с базой

1. `test_commercial_path_law13_e2e.py::test_b_paid_kick_through_shop_panel`
   — stale copy assertion («Предложи административное действие» vs актуальное
   «Предложи действие в отношении участника»); воспроизводится и на 7eecf718
   (см. `checks/law13-old-353-compare.log`, 1 failed/2 passed); не связано с 2.58.354.
2. `test_commercial_path_law13_e2e.py::test_d_owner_bypass_waives_payment_not_vote_or_checks`
   — на 7eecf718 проходил; на c140 preview отсутствующего участника возвращает
   честный `clarification`/«Этот участник сейчас не в чате.». Это намеренный
   systemic-контракт: intake не продаёт новую forward-модерацию отсутствующему
   участнику (`evidence/systemic-moderation-membership-20261216/README.md`).
3. `test_commercial_path_law13_e2e.py::test_k_execution_error_after_approval_refunds_and_never_claims_applied`
   — на 7eecf718 проходил; на c140 target left до исполнения → vote остаётся
   `executed` с authorized deferred/applied semantic (approved action не
   аннулируется уходом). Это намеренный systemic/hotfix контракт; новые
   exact-2.58.354 тесты `test_target_exit_during_open_vote_does_not_annul_approved_result`,
   `test_absent_target_ban_applied_and_verified`,
   `test_absent_target_ban_rejected_persists_durable_obligation` и др. — PASS
   (`checks/stale-contract-replacements.txt`, 9 passed).
4. `test_owner_free_stale_offer_01.py::test_legacy_shop_buy_free_error_texts`
   — известный pre-existing stale fake-catalog stub (`price_state` отсутствует);
   тест/продуктовый обработчик не менялись 2.58.353→2.58.354 (см. prior
   `lp-services-final-accept-353/GAPS.md` §6).
5. Отдельный чистый прогон image/commercial без stale law13: **220 passed**.
   Все остальные выполненные срезы — 0 failed.

## Production read-only проверка (13:38-13:42 UTC)

`production/readonly-check.json` (raw read-only snapshot) — **production
blocker**:

- **Systemd/ref:** active/running, MainPID **580191**, NRestarts=0,
  ExecMainStatus=0, deployed HEAD `eb41c177e…`, branch
  `release/2.58.354-lp`, tree `46f795381…`, manifest version `2.58.354`,
  dirty_tracked=false, only known untracked `.cache/Advanced/App/Apps`.
- **Static identity/import:** APP_VERSION **2.58.354**, SHOP_SCHEMA_VERSION
  **56**, SHOP_VOTES_SCHEMA_VERSION **55**, FACTORY_SET_SHA256_12
  **1ade908a92cc**, `seal_integrity {}`, moderation seals
  `shop-moderation-intent-10/6191ccca6d9b` and
  `shop-moderation-edit-intent-06/200455ab1dd4`, prompt audit
  **405/96/94/2/0**, `DurableUpdateDispatcher` in `bot.py`, moderation_join
  router/setup present.
- **Schema/state preserved (all true):** SQLite user_version **65**,
  schema_migrations 54/max65, 23 mca_incidents columns + job_evidence_json,
  171 tables/308 indexes/6 triggers, tg_chat_membership 86; vote
  `235506abaff844579b648dc51417decb` executed/reconciled:ban:479167456;
  order `ad403a76eb6b7b47a2e2425df4504098` delivered v9/admin_bypass/no
  payment charge; effect ban applied/receipt reconciled; directive
  `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` active trigger
  `moderation_target_join` target 479167456 ban deferred; clarification
  message 1284945 exactly once; ballots 23 = `[0]=12, [1]=10, []=1`,
  max_updated_at 1797379012, old SHA **reproduced**; orders 87
  (38 cancelled/49 delivered; 43 admin_bypass/44 zero_price), votes 47,
  ballots 98, moderation rules 0, shop ledger 0, active directives 2,
  claims held 3/released 9, paused jobs 9 same IDs; PG settings counts
  bot_settings 589, chat_profiles 4 (4 with params), param_permissions 1,
  max updated_at 2026-12-16 12:53:14Z (read-only PG session); raw Telegram
  getChat/getChatMember target `ChatMemberBanned` status `kicked`,
  until_date epoch 0.
- **CRITICAL FAIL:** `GET /healthz` local `127.0.0.1:8000` and public
  `https://admin-bot.duckdns.org/healthz` → HTTP 000 timeout (curl 12s),
  because event loop blocked since **13:00:36Z**; `loop_lag` grew
  5,247 ms → 2,525,652 ms by 13:42:37. Thread stack at 13:39:37:
  `bot.py:376 _shop_worker_loop` → `handlers/shop_panel.py:7623 sweep_shop_windows`
  → `services/shop_panel_store.py:2796 expire_due_drafts` →
  `services/shop_panel_store.py:1723 atomic` →
  `services/sqlite_write_gate.py:238 sync_write_guard` →
  `services/sqlite_write_gate.py:151 acquire_sync` (`Condition.wait`).
  Other threads idle; sole event loop waits synchronously on the shared write
  gate, preventing the owner from releasing it.
- Thus persistent data and deployed version/schema are preserved, but the
  **deployed bot is not serving requests** and the production deployment
  cannot be accepted as healthy.

## Live Telegram gateway

`python3 -m tools.telegram_e2e.gateway_cli --mode local status` → **exit 5**,
`network_unavailable` / `runner_unreachable` (`live/telegram-gateway-status.txt`).
No live Telegram action, Stars or production mutation.
