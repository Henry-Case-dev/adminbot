# GAPS / блокеры — LP-SERVICES-FINAL-ACCEPT-354

## 1. КРИТИЧЕСКИЙ production blocker: deployed 2.58.354 event loop deadlocked

- Production VPS `192.255.209.205:/var/www/admin_bot`, exact deployed ref
  `eb41c177e16c5b638bfdd4fa3f2642e5244d4659` (`release/2.58.354-lp`), PID
  **580191**, systemd active/running, NRestarts=0, ExecMainStatus=0.
- С **13:00:36Z** (через ~5 минут после старта) `loop_lag` растёт непрерывно:
  5,247 ms → 65,263 → 125,274 → … → 2,525,652 ms at 13:42:37. Последняя
  нормальная активность — 13:00:31; после этого только watchdog snapshots.
- Local `http://127.0.0.1:8000/healthz` и public
  `https://admin-bot.duckdns.org/healthz` → HTTP 000 timeout (12s curl).
- Event-loop main thread stack: `bot.py:376 _shop_worker_loop` →
  `handlers/shop_panel.py:7623 sweep_shop_windows` →
  `services/shop_panel_store.py:2796 expire_due_drafts` → `1723 atomic` →
  `services/sqlite_write_gate.py:238 sync_write_guard` → `151 acquire_sync`
  (`Condition.wait`). Other threads idle; synchronous `acquire_sync` on sole
  event loop waits for shared gate owner and prevents loop progress.
- **Персистентное состояние сохранено** (read-only check): schema 65/56/55,
  vote executed/reconciled, order delivered v9/admin_bypass/no charge, effect
  applied, active guard directive, clarification 1284945 once, ballots
  23 (12/10/1) + old SHA reproduced, orders 87/votes 47/ledger 0, active
  directives 2, claims 3+9, paused jobs 9, PG settings counts, raw Telegram
  target kicked until_date=0. All checks in `production/readonly-check.json`
  true except `health_200_version_2_58_354`.
- **Это блокирует production acceptance и закрытие EPIC-LP.** No production
  mutation/restart was performed by executor (evidence-only mandate). Required
  next action: owner/forward-fix for event-loop blocking
  `expire_due_drafts`/synchronous gate acquisition (or approved recovery
  restart), then re-run health + read-only state check. Evidence:
  `production/readonly-check.json`, `production/event-loop-deadlock.txt`,
  `production/final-blocker-check.txt`.

## 2. Live Telegram gateway unavailable (platform blocker)

`python3 -m tools.telegram_e2e.gateway_cli --mode local status` →
exit 5, `ok=false`, `network_unavailable` / `runner_unreachable`
(`live/telegram-gateway-status.txt`). Official Telegram Web/client, real
message delivery/profile `setMyProfilePhoto`, real Stars/refunds and live
actions in «Тестовая» не проверялись; no owner QA, no production mutations,
0 real Stars. После восстановления транспорта и production reboot выполнить
целевые допустимые live-проверки (не блокируя независимую работу).

## 3. Real image provider / real Stars / external clients

- Image probe (§5.1) использует только `services.image_provider_sim` как
  внешнюю границу; реальный платный генератор/изображение не вызывались
  (0 paid calls). Реальные Stars-платежи/refunds не выполнялись.
- Совместимость/качество реального provider — отдельное свойство уровня C,
  не требуется для подтверждения продуктового механизма без разрешённого
  платного вызова.

## 4. Production PostgreSQL overlay/persona path

Read-only просмотрены только counts/max updated_at в PG (`bot_settings 589`,
`chat_profiles 4`, 4 with params, `param_permissions 1`, max updated_at
12:53:14Z). Фактическое чтение/запись/истечение production overlay/persona
через живой PG-контур не выполнялось (нельзя мутировать production; exact
product tests use isolated SQLite/contract doubles). Это отдельный
post-recovery шаг.

## 5. Real-model exact-c140 rerun

0 новых платных LLM-вызовов. Переиспользованы валидированные evidence:
`shop-exec-personality-final-60235` (84/84 live + 11/11 restart),
`shop-natural-purchase-01` (27/27), combined 8/8+71/71 (`ddf0d602`) и F-01
recheck 6/6+4/4 (`d04d56a4`) с эквивалентностью (см.
`reuse/prior-evidence-equivalence.md`). Точный semantic re-run на c140 не
выполнялся; production blocker п.1 не позволяет live-приёмку.

## 6. Exact-c140 visual re-render

Точная перерисовка на c140 не выполнялась; reuse visual evidence на
предках + неизменность visual/product/prompt файлов и exact probes/tests.
Аватар/аукцион/owner-free dormant screens остаются на ранее отрисованном
evidence; official Telegram — live gap п.2.

## 7. Pre-existing stale tests / test drift

- `tests/test_commercial_path_law13_e2e.py`: 3 failed на c140:
  - `test_b_paid_kick_through_shop_panel` — stale copy assertion; падает и на
    7eecf718 (clean archive compare: 1 failed, 2 passed).
  - `test_d_owner_bypass_waives_payment_not_vote_or_checks` и
    `test_k_execution_error_after_approval_refunds_and_never_claims_applied` —
    старые ожидания; на 7eecf718 проходили, на 2.58.354 изменены намеренным
    systemic/hotfix контрактом (absent target not sold new forward moderation;
    approved vote remains executed/deferred). Новые exact-2.58.354 tests
    (9 targeted + полный systemic/hotfix/vote 95 passed) подтверждают
    намеренное поведение.
- `tests/test_owner_free_stale_offer_01.py::test_legacy_shop_buy_free_error_texts`
  — pre-existing stale fake-catalog stub (41 passed/1 failed), файл/обработчик
  не менялись 2.58.353→2.58.354.
- `test_round1025_f8_registry.py` 9 base-identical падений из prior release
  остаются историческим долгом (не перепроверялись в focused-проходе).

## 8. Known low residual

O-01 LOW (320px active tab в scrollable strip) — pre-existing, вне
F-01/T-01/P0D и вне этого сервис-пакета; не новый дефект.

## 9. Scope integrity

Production не мутировался; `plans/workflow.db`, AGENTS, product/tests/version
не изменялись; workflow-задача не отмечалась; финальное одобрение не выдано.
