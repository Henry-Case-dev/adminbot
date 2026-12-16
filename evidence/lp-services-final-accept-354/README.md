# LP-SERVICES-FINAL-ACCEPT-354 — остальные услуги Living Personality на deployed 2.58.354

- **Задача:** EPIC-LP-SERVICES-FINAL-ACCEPT-01 (не-авторский acceptance executor).
- **Точный продуктовый кандидат:** `c14067c2da9160f0bd863d94dc60af9224dfd406`
  (tree `ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d`), версия **2.58.354**,
  schema global `user_version 65`, shop schema **56**, shop votes schema
  **55**, factory set `1ade908a92cc`, seal `{}`, prompt audit
  **405/96/94/2/0**.
- **Deployed ref:** `eb41c177e16c5b638bfdd4fa3f2642e5244d4659`
  (branch `release/2.58.354-lp`, tree
  `46f795381cd55fcb8a96eb4158342357d1053845`); product diff vs candidate вне
  evidence пуст.
- **Worktree / branch:** `/scratch/worktrees/b09e23f3a1543f6e/LP-SERVICES-FINAL-ACCEPT-354`
  / `evidence/lp-services-final-accept-354`; база evidence — `eb41c177e…`.
  Изменён только пакет `evidence/lp-services-final-accept-354/**`.
- **Роль:** evidence-only; product/tests/version/AGENTS/workflow/production не
  изменялись; workflow-задача не отмечалась; финального одобрения нет.

## Критический production blocker

**Deployed 2.58.354 не отвечает на health-запросы с 13:00:36Z** (при активном
PID 580191, NRestarts=0). Event loop завис в синхронном ожидании общего
write-gate:

`bot.py:376 _shop_worker_loop` → `handlers/shop_panel.py:7623 sweep_shop_windows`
→ `services/shop_panel_store.py:2796 expire_due_drafts` → `1723 atomic` →
`services/sqlite_write_gate.py:238 sync_write_guard` → `151 acquire_sync`
(`Condition.wait`). Остальные потоки простаивают; цикл не может продолжить
работу и отпустить gate. `loop_lag` растёт с 5.2 с до 2.5M+ мс (13:00–13:42);
`/healthz` local/public → HTTP 000 timeout (12s curl).

**При этом персистентное состояние проверено read-only и сохранено:** vote
`235506abaff844579b648dc51417decb` executed/reconciled ban, order
`ad403a76eb6b7b47a2e2425df4504098` delivered v9/admin_bypass/no charge,
effect ban applied, guard directive active on moderation_target_join,
clarification 1284945 ровно один раз, ballots 23 (`12/10/1`) и hash
совпали, orders 87 / votes 47 / ledger 0 / active directives 2 / paused jobs
9 / claims 3 held+9 released; schema 65/56, factory/seals/audit верны;
raw Telegram target kicked/`until_date=0`; PG settings counts прочитаны
read-only. Подробно: `production/readonly-check.json`,
`production/event-loop-deadlock.txt`, `production/final-blocker-check.txt`.

**Вывод:** функциональные контракты услуг на exact candidate подтверждены,
но production acceptance **FAIL/BLOCKED**; закрывать EPIC-LP нельзя до
устранения deadlock/forward-fix/перезапуска и повторной проверки health.

## Exact-candidate проверки (2.58.354)

- **Probes:** image-delivery **26/26 PASS**; vote→BotPersonaPort→Writer
  persona **10/10 PASS**.
- **Combined harnesses:** 93/93 + 150/150 PASS.
- **Pytest:** personality lifecycle 176; votes services 221; auction/refund/
  financial 121; avatar/web 153; image/commercial clean 220; tasks/durable
  248; price/owner-free/tariff clean 116; tariff/inheritance/commercial 90;
  panel/natural/tariffs 274; systemic+hotfix+vote+integrity+T01 95; key named
  actual-effect 35; prompt audit+schema 14. Итого основных чистых проверок —
  **1763 passed, 0 failed** (см. `RESULTS.md`).
- **Honest stale failures preserved:** `test_commercial_path_law13_e2e.py`
  3 failed (b — stale copy, base-known; d/k — старые ожидания, изменённые
  намеренным systemic/hotfix absent-target/deferred contract; на 7eecf718
  b падал, d/k проходили — см. `checks/law13-old-353-compare.log`);
  `test_owner_free_stale_offer_01.py` 41 passed/1 known stale fail.
- **Version/import:** 2.58.354, migration 65, shop 56, votes 55, factory
  `1ade908a92cc`, seal `{}`, audit 405/96/94/2/0; `node --check`,
  compileall, diff check — OK.
- **Reuse:** real-model evidence (`shop-exec-personality-final-60235`
  84/84+11/11, `shop-natural-purchase-01` 27/27, combined 8/8 71/71,
  F-01 recheck 6/6+4/4) и visual (Web/MiniApp 2092/2092, T01 1974/1974,
  P0D/Law14 241/241) — без новых платных вызовов; эквивалентность и
  изменения 2.58.354 — `reuse/prior-evidence-equivalence.md`.

## Live Telegram

`gateway_cli --mode local status` → **exit 5**, `network_unavailable` /
`runner_unreachable` (`live/telegram-gateway-status.txt`). Live Telegram,
Stars, реальный image provider и production mutations не выполнялись.

## Материальные дефекты и рекомендация

- **Functional-дефекты услуг:** 0 в выполненном exact-объёме.
- **Production blocker:** critical event-loop deadlock/health failure —
  см. выше; требуется owner/forward-fix решение и безопасный restart, затем
  повторная read-only проверка health/state. **Финальное закрытие EPIC-LP не
  рекомендовано до этого.**
- Остаточные gaps: `GAPS.md`; команды/пути: `commands.txt`; сводка:
  `checks/summary.json`; контрольные суммы: `SHA256SUMS`.
