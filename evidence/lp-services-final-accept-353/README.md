# LP-SERVICES-FINAL-ACCEPT-01 — остальные услуги Living Personality на 2.58.353

Evidence-пакет для задачи `EPIC-LP-SERVICES-FINAL-ACCEPT-01`: проверка
фактических пользовательских эффектов остальных услуг EPIC-LIVING-PERSONALITY
на финальном интегрированном кандидате **2.58.353**, с переиспользованием
ранее одобренных доказательств и честной фиксацией postdeploy/live пробелов.

- **Product candidate:** `7eecf71820609f7858388f5bc44c37f8c6405b0c`
  (tree `76e70e9901625b02a0bcf4b5dc9935a7403e8926`), `APP_VERSION 2.58.353`,
  `user_version 65`, shop schema `56`, factory set `1ade908a92cc`, seal `{}`,
  prompt audit `402/96/94/2/0`.
- **Release/evidence lineage:** `c711544c` / review `5dbc7c410` (product
  `7eecf718`); ветка `evidence/lp-services-final-accept-353` от
  `5dbc7c410`. Продуктовый diff против `5dbc7c410` вне `evidence/` — пуст;
  этот пакет добавлен только под `evidence/lp-services-final-accept-353/**`.
- **Роль:** Builder / acceptance executor (evidence-only). Product/runtime,
  tests, `AGENTS.md`, `plans/workflow.db`, deploy, production, реальные
  Stars/Telegram/LLM/image-provider не изменялись и не вызывались. Задача
  workflow не отмечалась, финальное одобрение не выдавалось.

## Что проверено

Полная матрица — `MATRIX.md`; переиспользование и эквивалентность —
`reuse/prior-evidence-equivalence.md` + `reuse/prior-evidence-index.json`;
пробелы — `GAPS.md`; команды — `commands.txt`; сводка — `checks/summary.json`.

**14/14 категорий услуг — PASS на точном 2.58.353**, 14/14 также
поддержаны переиспользованным approved evidence, подтверждённых материальных
дефектов продукта — **0**:

1. Покупка временной личности, естественное продолжение group/private
   checkout (plain/reply), content confirm, тарифы, preview, owner-free/платёж,
   изоляция участников/topic, 3-минутное истечение.
2. Фактический Writer payload/lineage: купленный Core ровно 1 раз в реальном
   `DirectChatService._l2_write_answer`, базовый Core отсутствует, lineage
   `temporary/shop_purchase` + ids/expiry/revision, machine stage без Core,
   другой чат изолирован.
3. Истечение/отмена/admin cancel/восстановление базового Core/замена/restart
   идемпотентность; честные 409/503/404/403.
4. `personality_vote`: нативный poll, голоса/кворум, реальная запись в
   `bot_persona` через `BotPersonaPort` и попадание в `<Persona>Характер`
   Writer-промпта, истечение и возврат baseline; admin-правка не перетирается.
5. Аукцион/перебитие: формула цены, CAS/claim swap атомарно с оплатой, два
   конкурентных покупателя, защита moderation/vote, admin seizure, stale
   confirm, восстановление старого эффекта при сбое нового.
6. Возвраты: полный возврат прежнему плательщику только после применения
   нового эффекта, ровно один outbox/ledger/refund, fault второго INSERT →
   rollback → retry once, pending/attention/refunded в покупках/статусе/истории,
   free/admin без фиктивного возврата.
7. Аватар: покупка/тиры/owner-free, реальные байты профиля/audit, глобальная
   область, restore baseline/cleanup по expiry, failure/refund без half-apply,
   unknown outcome attention без повторного apply, restart/reconcile.
8. Пакеты генераций: оплата/owner-free, durable лот `pack_size` ровно один раз,
   replay/restart без дублей, накопление, free daily quota, атомарный резерв,
   commit только после доставки, release при сбое, заморозка при подтверждённом
   refund.
9. Реальная генерация/доставка изображения: симулирована только внешняя
   граница провайдера (`image_provider_sim`, §5.1); реальные quote/invoice20★,
   virtual payment, worker, `produce_artifact`/`deliver_artifact`, durable
   artifact bytes, ровно одно фото с теми же байтами, квитанция/credits
   3→2 только после доставки; реальный сетевой клиент не создавался.
10. Покупки/история/активные услуги: канонический срок/отсчёт/часовой пояс,
    различимые обязательства и привязанные кнопки отмены, корректные статусы,
    чужие покупки скрыты.
11. Индивидуальные тарифы/наследование/override, owner-free и публичная цена,
    missing/invalid ≠ free, disabled скрыт, динамическая витрина, frozen
    snapshot истории.
12. Платежи/отмена/сбой/восстановление: один ledger credit, pre-checkout
    проверки, отмена/expiry без эффекта/ledger, durable retry/outbox/lease,
    restart без двойного исполнения.
13. Длительные обязательства: одноразовые/отложенные/периодические/бессрочные/
    событийные/медиа/фото-повтор 7 дней, цепочки/30 шагов, restart/expiry/
    cancel/shortfall.
14. Law14/P0D и combined UX: авторский пул `CHAT_ERROR_PHRASES` сохранён,
    личность меняет Writer Core, не полномочия/машинные стадии; combined
    commercial/tariff/active/UX изменения не регрессируют услуги.

## Exact-candidate проверки этого пакета

Ключевые логи (все на дереве `7eecf718`):

| Проверка | Результат | Лог |
|---|---|---|
| Personality + natural group + checkout lifecycle + pending plain + admin cancel (5 files) | **176 passed** | `logs/pytest-personality-lifecycle.txt` |
| Personality vote / poll / lifecycle / effects / handlers / store / policy (11 files) | **221 passed** | `logs/pytest-votes-services.txt` |
| Auction / conflict / settlement r2-r5 / financial r5-r9 / dynamic panel (15 files) | **121 passed** | `logs/pytest-auction-refund-financial.txt` |
| Avatar effect / tier confirm / shop web (3 files) | **153 passed** | `logs/pytest-avatar-web.txt` |
| Image credits / image effect / provider sim / acceptance virtual / commercial law13 (5 files) | **233 passed**, 1 pre-existing stale assertion | `logs/pytest-image-commercial.txt` |
| Tasks / agentic / calendar / shortfall / event context / durable / core (12 files) | **248 passed** | `logs/pytest-tasks-durable.txt` |
| Price/tariffs/owner-free/admin/inheritance/commercial clean suites | **116 passed** + **90 passed** | `logs/pytest-price-ownerfree-tariff-clean.txt`, `logs/pytest-tariff-inheritance-commercial.txt` |
| Panel/natural purchase/tiers/duration/moderation intake (7 files) | **274 passed** | `logs/pytest-panel-natural-tariffs.txt` |
| Named key actual-effect tests (`-v`) | **35 passed** | `logs/pytest-key-services-named.txt` |
| **Independent image package → generation simulator → artifact → delivery probe** | **26/26 PASS** | `checks/image-delivery-probe.json` / `.log` |
| **Independent personality_vote → BotPersonaPort → Writer persona block probe** | **10/10 PASS** | `checks/vote-persona-probe.json` / `.log` |
| Pre-existing stale test logs (сохранены честно) | 41 passed/1 failed; 13 passed/1 failed; 116 clean + общий order-sensitive лог | см. `GAPS.md` §6 |

Переиспользовано без нового запуска (тот же кандидат/эквивалентность):

- exact 2.58.353 `shop-universal-accept-final-353`: combined seams **93/93**,
  deterministic acceptance **150/150**, F-01 probe **17/17**, P0D/Law14
  **316+10**, vote broad **304**, vote integrity **24**, T01 **4**, prompt
  **190**, audit **12**, schema **2**; независимый финальный review
  **APPROVED** (`evidence/shop-universal-accept-final-review-01/REVIEW.md`).
- real-model: `shop-exec-personality-final-60235` **84/84 live + 11/11 restart**
  (реальный Writer/отмена/истечение/замена) и `shop-natural-purchase-01`
  **27/27** (естественная покупка личности в группе), оба — предки 7eec,
  ключевые модули/метод Writer идентичны; новых платных вызовов **0**.
- visual: T-01 Telegram **1974/1974**, P0D/Law14 **241/241**, checkout UX
  **2092/2092** (Web/MiniApp+Telegram), owner-free Telegram **137 checks**;
  финальное ревью приняло эквивалентность для 2.58.353.

## Подтверждённые дефекты

**Материальных дефектов продукта — 0.** Два падающих теста и один
order-sensitive тест в общем прогоне — pre-existing test-harness/oracle drift,
не дефекты услуги (детали и доказательства в `GAPS.md` §6); тесты и продукт
не менялись в evidence-ветке.

## Что осталось после этого пакета (postdeploy / live)

См. `GAPS.md` полностью: deploy 2.58.353 в безопасном окне с backup/rollback;
live Telegram/Stars/profile API/официальный клиент (сейчас gateway exit 5
`network_unavailable`/`runner_unreachable`); реальный image provider (не
вызывался по §5.1); production PostgreSQL overlay/persona путь; real-model
semantic re-run на exact 7eec (0 новых платных вызовов, reused ancestors);
exact-7eec перерисовка dormant сервис-специфичных экранов.

## Ограничения пакета

Это **не** замена независимому финальному review (он уже APPROVED для
`7eecf718`/`c711544c`) и **не** DONE-заявка: workflow-задача не отмечена,
production не тронут, реальные Telegram/Stars/LLM/image-provider не
использовались. Evidence-коммит содержит только
`evidence/lp-services-final-accept-353/**`; временные каталоги проб удалены.
