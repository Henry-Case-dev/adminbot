# MATRIX — остальные услуги LP на deployed 2.58.354

Кандидат: **`c14067c2da9160f0bd863d94dc60af9224dfd406`** (tree
`ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d`, версия **2.58.354**, deployed
ref `eb41c177e16c5b638bfdd4fa3f2642e5244d4659`). Все exact-кандидатные
probes/tests выполнены на этом дереве; line-by-line reused evidence — в
`reuse/prior-evidence-equivalence.md`.

> **Сквозной production blocker (не продуктовый код-вердикт, но блокер
> закрытия EPIC-LP):** deployed процесс PID 580191 активен, но event loop
> завис с 13:00:36Z в `sync_write_guard`/`acquire_sync` на event loop
> (`bot.py _shop_worker_loop -> handlers/shop_panel.sweep_shop_windows ->
> services/shop_panel_store.expire_due_drafts -> atomic ->
> sqlite_write_gate.acquire_sync`); `/healthz` local/public таймаутится,
> `loop_lag` растёт до 2.5M+ ms. Персистентное состояние (vote/order/effect/
> guard/clarification/ballots/настройки) проверено и сохранено; сам бот не
> обслуживает запросы. Подробно: `production/event-loop-deadlock.txt`.

| # | Услуга / фактический пользовательский эффект | Exact-2.58.354 проверка | REUSE / эквивалентность | Итог |
|---|---|---|---|---|
| 1 | **Покупка временной личности**: `/shop`/natural group checkout → content confirm → тариф/preview → заказ/счёт или owner-free; чужая переписка/другой участник/топик не перехватываются | `logs/pytest-personality-lifecycle.txt` **176 passed** | prior `shop-natural-purchase-01` 27/27 real-model; `shop_personality_*`/prompt files unchanged 2.58.353→2.58.354 | **PASS + REUSE** |
| 2 | **Личность в Writer**: купленный Core ровно 1 раз в реальном `_l2_write_answer`, базовый Core отсутствует, lineage temporary/shop_purchase, машинные стадии изолированы | named key actual-effect log includes `test_personality_purchase_applies_effective_core_and_restores`, `test_purchased_core_reaches_writer_payload_with_lineage`, `test_real_l2_writer_messages_carry_purchased_core`, `test_personality_users_are_isolated` — **35 passed** | `shop-exec-personality-final-60235` 84/84 live + 11/11 restart (ancestor; `prompt_composer`/personality effect/session identical); F-01 real-model checkup 4/4 | **PASS + REUSE** |
| 3 | **Истечение/отмена/admin cancel/восстановление базового Core/замена/restart/409-503-404-403** | `logs/pytest-personality-lifecycle.txt` **176 passed** + named cancel/expiry tests in **35 passed** | prior exact 2.58.353 package + real-model cancel/expiry/replacement/restart; `services/shop_personality_*`/`direct_chat_service.py` unchanged | **PASS + REUSE** |
| 4 | **`personality_vote` → durable persona/Writer**: native poll → approve → `BotPersonaPort` → `bot_persona` `<Persona>Характер` → expiry restore; admin change не перетирается | `scripts/run_vote_persona_probe.py` **10/10 PASS** на c140; `logs/pytest-votes-services.txt` **221 passed**; `logs/pytest-systemic-hotfix-vote.txt` **95 passed** (новые self-close/absent-target/join tests) | exact 2.58.353 probe 10/10; `shop_vote_lifecycle.py`/`shop_votes.py` изменены systemic/M-01 и перепроверены точными тестами на c140 | **PASS + REUSE** |
| 5 | **Аукцион/перебитие**: formula, CAS/claim swap с оплатой, два конкурентных покупателя, protection moderation/vote, admin seizure, stale confirm, восстановление при сбое нового | `logs/pytest-auction-refund-financial.txt` **121 passed**; named auction tests в **35 passed** | `services/shop_auction.py`/`shop_claims.py` не менялись 353→354; prior approved auction/conflict evidence | **PASS + REUSE** |
| 6 | **Возвраты/refund**: полный возврат прежнему плательщику только после применения нового эффекта, один outbox/ledger, fault rollback/retry once, честные pending/attention/refunded, free/admin без фиктивного возврата | `logs/pytest-auction-refund-financial.txt` **121 passed**; `logs/pytest-systemic-hotfix-vote.txt` **95 passed**; `logs/pytest-image-commercial-clean.txt` **220 passed** | prior exact evidence; external Stars boundary simulated (0 real Stars) | **PASS + REUSE** |
| 7 | **Аватар**: покупка/тиры/owner-free, реальное применение профиля/setMyProfilePhoto, audit, restore baseline/cleanup, failure/refund без half-apply, restart/reconcile | `logs/pytest-avatar-web.txt` **153 passed**; named avatar tests в **35 passed** | `services/shop_avatar.py`/`shop_avatar_effect.py` unchanged; prior approved avatar evidence; real Telegram profile API platform gap | **PASS + REUSE** |
| 8 | **Пакеты генераций/кредиты**: pack_size durable lot ровно один раз, накопление, free daily quota, атомарный резерв, commit только после доставки, release/freeze | `logs/pytest-image-commercial-clean.txt` **220 passed** (image_credits/image_effect/provider_sim/virtual_e2e); named image tests в **35 passed** | `services/shop_image_effect.py`/`image_credits.py` unchanged; prior exact 2.58.353 evidence | **PASS + REUSE** |
| 9 | **Фактическая генерация/доставка изображения (§5.1)**: invoice → virtual payment → worker credit → `image_provider_sim` ARTIFACT → durable artifact bytes → одно фото с теми же байтами → receipt/credit consume 3→2 | `scripts/run_image_delivery_probe.py` **26/26 PASS** на c140 (JSON binds c140/tree) | real provider не вызывался; `shop-image-credits-review-final2` reuse; §5.1 boundary simulation only | **PASS + REUSE** |
| 10 | **Покупки/история/активные услуги**: canonical deadline/timezone, distinct obligation/buttons, statuses, foreign isolation; T01 closes_at | `logs/pytest-panel-natural-tariffs.txt` **274 passed**; personality lifecycle 176 includes active/checkout UX; `logs/pytest-prompt-audit-schema.txt` 14 passed | prior combined final review + T01 visual 1974/1974; Web checkout visual 2092/2092; new systemic changes don't alter markup/copy | **PASS + REUSE** |
| 11 | **Индивидуальные тарифы/owner-free/наследование/commercial**: actual server price, owner 0/payable, missing/invalid ≠ free, disabled hidden, frozen snapshot | `logs/pytest-price-ownerfree-tariff-clean.txt` **116 passed**; `logs/pytest-tariff-inheritance-commercial.txt` **90 passed**; `logs/pytest-ownerfree-stale.txt` 41 passed, 1 known stale fail | prior owner-free/price/visual evidence; `services/shop_catalog.py`/`shop_commercial_display.py` unchanged; stale test unchanged/base-known | **PASS + REUSE** |
| 12 | **Платежи/отмена/сбой/восстановление**: one ledger credit, pre-checkout, cancel/expiry no effect/ledger, durable retry/outbox/lease, restart no double execute; **systemic absent-target deferred obligations** | `logs/pytest-tasks-durable.txt` **248 passed**; auction/financial **121**; avatar **153**; image-clean **220**; systemic/hotfix **95 passed**; named **35 passed** | new 2.58.354 hotfix/systemic changed `services/shop_vote_lifecycle.py`, `shop_votes.py`, `moderation_deferred.py`, `moderation_restoration.py`, `handlers/moderation_join.py`; exact tests on c140 cover M-01 stale result edit, absent target apply/deferred, guard restore; old `test_commercial_path_law13_e2e` d/k expectations stale (see RESULTS) | **PASS + REUSE** |
| 13 | **Длительные обязательства/универсальные поручения**: one-shot/delayed/periodic/indefinite/event/media/photo-repeat 7d, chains/30 steps, restart/expiry/cancel/shortfall | `scripts/run_combined_seams.py` **93/93 PASS** + `run_deterministic_acceptance.py` **150/150 PASS** на c140; `logs/pytest-tasks-durable.txt` **248 passed** | prior combined final review; exact c140 harness rerun confirms still intact after systemic 2.58.354; 0 paid LLM/image calls | **PASS + REUSE** |
| 14 | **Law14/P0D и combined UX**: authorial `CHAT_ERROR_PHRASES` untouched, personality changes Writer Core not permissions/machine stages; combined commercial/UX not regressed | exact c140 named key tests 35, systemic/hotfix 95, combined harness 93+150, prompt audit 12 + counts 405/96/94/2/0; `logs/pytest-image-commercial-clean` 220 | prior P0D/Law14 visual 241/241, T01 visual 1974/1974, combined final review; `smartmodule_phrases`/`direct_chat_service` unchanged 353→354; no render on c140 (GAP) | **PASS + REUSE** |

## Итог

- **Функциональные контракты 14/14** подтверждены на exact c140 (probes 26+10,
  combined 93+150, focused pytest groups, fresh systemic/hotfix/vote 95).
- **Подтверждённые материальные дефекты услуги:** 0 в выполненном
  functional-объёме.
- **Production acceptance: FAIL/BLOCKED** — deployed 2.58.354 event loop
  deadlocked/health unavailable; persistent state проверено и сохранено
  (`production/readonly-check.json`; все checks кроме health — true).
- **Финальное закрытие EPIC-LP не рекомендуется** до устранения production
  deadlock/forward-fix/restart и повторной health/state проверки.
