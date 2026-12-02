# Релиз 2.58.294 — независимый assembly review

**Роль:** независимый Reviewer (сборка). Продукт, тесты и общие планы не редактировались; проверялся фактический кандидат, его вызовные пути, реальная миграция и реальные прогоны.
**Кандидат:** `8649885242bb0c14ace74ef5bb09c499a94a9d35`, tree `74f15f4d3d806f7c3c51a19a045c0aeda6b81445`, 60 файлов, `+19105 / −101`.
**База:** `12ad31816` (2.58.293, deployed, schema v52). **Ветка:** `release/2.58.294`. **Docs:** `ac4746abc` (только `plans/reports/release-2.58.294-assembly.md`).
**Дата:** 2026-12-02.

## Вердикт

**APPROVED_FOR_DEPLOY — код-онли, магазин остаётся закрытым для продаж.**

Сборка честная: union пяти кандидатов побайтово/three-way воспроизводим, миграция v53 проверена на реальной v52-БД, версия 2.58.294 обратима, заявленные наборы тестов не дают новых падений относительно базы, маршруты и JS-контракт зелёные, UI витрины отрендерен независимо (Playwright + Browser Use). Ни один товар на этом релизе не может быть продан: у `image_generation` нет заводской цены и нет ключей в реестре параметров, у остальных товаров нет исполнителей. Это осознанно закрытое, а не скрыто-сломанное состояние.

Блокирующих дефектов продукта, данных, денег или безопасности в объёме этого релиза не найдено. Найдены два существенных остатка, не блокирующие код-деплой: дрейф пинов `REGISTRY` в 45 тестовых файлах (F1) и невозможность сконфигурировать/продать `image_generation` через штатную поверхность (F2). F1 — follow-up с точным фиксом; F2 — обязательное условие перед включением продаж, не перед деплоем.

---

## 1. Union пяти кандидатов

Метод: для каждого кандидата взят diff от его собственной базы; множества файлов сопоставлены; для файлов с единственным источником blob релиза сравнён с blob кандидата; для расходящихся источников выполнен `git merge-file --diff3` (ancestor = база кандидата, ours = 12ad31816, theirs = тип кандидата) и результат сравнён с blob релиза.

| Проверка | Результат |
|---|---|
| Файлов с единственным источником | 44 |
| Из них blob релиза == blob кандидата | **37** |
| `bot.py`, `web/app.py` | three-way merge воспроизводит blob релиза **байт-в-байт** |
| `services/database.py` | ручной union v52+v53; merge3 даёт ожидаемый конфликт ровно в двух местах (список шагов, `_migrate_shop_v53`), релиз содержит оба шага по порядку |
| `config/settings.py` | merge3 + версионный bump: обратная замена `2.58.294→2.58.293` даёт merge3-blob байт-в-байт; `SHOP_PAYLOAD_SECRET` на месте |
| `plans/docs/param-registry-round1025.meta.md` | обратная замена `2.58.294→2.58.291` даёт blob C1 байт-в-байт (счётчики 692/123/121/23) |
| `tests/test_lp11a_memory_topics.py` | релиз == blob базы: вариант C1 (helper) семантически перекрыт базой 2.58.293 (`head = max(migration_steps())`), дубль не внесён |
| C1/C2 пересечение (7 shop-файлов) | все **идентичны blob C2** (`handlers/shop.py`, `shop_catalog/store/orders/service/grants`, `test_shop_durable`) |
| C4/C5 пересечение (5 файлов) | все **идентичны blob C5** (`deploy_identity`, `source_reader`, 3 теста) |
| `plans/reports/*` в продуктовом коммите | **отсутствуют** (C1-отчёт `epic-shop-core-review-r1.md` корректно исключён) |
| Файлов в релизе, но не у кандидатов | 4: версии в `test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2/b3_status_e2e.py` + пин `test_unified_image_request_round1026.py` |

Две правки сборки сверх кандидатов в файлах C3 — независимо проверены и корректны: пин `tests/test_budget_guardrails_round1024.py` 676→692 (фактический `len(pc.REGISTRY) == 692`) и шестой товар в `tests/test_shop_web.py` (реальный каталог действительно содержит `image_generation`, цена отсутствует, checkout `not_configured`). Целевые тесты этих пинов: `TestCatalogPins` + `TestBoundsA3` — 12 passed; `test_shop_web::test_catalog_missing_price_...` — 1 passed.

## 2. Миграция v53 на реальной v52-БД

Создана настоящая v52-БД кодом базы `12ad31816` (`user_version=52`, 52 строки `schema_migrations`, `action_grants` есть, `shop_orders` нет), затем открыта кодом релиза.

| Проверка | Результат |
|---|---|
| `user_version` после initialize | **53** |
| Таблицы магазина | **5**: `shop_orders`, `shop_order_events`, `shop_ledger`, `shop_idempotency`, `shop_refund_tx_bindings` |
| Индексы магазина | **10** (5 UNIQUE, включая частичные `idx_shop_orders_payment_charge`/`idx_shop_ledger_confirmed_refund`, + 5 обычных). В handoff указано «5 индексов» — фактически 10, DDL в `SHOP_INDEX_DDL` |
| Строка миграции | ровно одна `53 / shop_durable_v53`, checksum `b1175773…` |
| Дубликаты v52 | нет: 52 строки до, 53 после, `52/action_grants_v52` одна |
| Второй `initialize` | полный no-op (тот же user_version, те же строки, те же объекты) |
| Уже-53 | повторного применения нет |
| `migration_steps()` | 53 шага, версии ровно 1..53 без дублей, имена `52 action_grants_v52`, `53 shop_durable_v53` |
| Синтетическая 54 | применяется после 53 (таблица создана, строка 54 записана) |
| Startup-guard | на копии «v53 без `action_grants`» initialize падает `RuntimeError: shop schema v53 is applied without the v52 action_grants schema…` |
| v54 в релизе | **нет**: максимальный шаг 53, констант/строк `v54` в `services/database.py` нет |

## 3. Версия 2.58.294

5 файлов / 9 вхождений: `config/settings.py` (1), `plans/docs/param-registry-round1025.meta.md` (1), `tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3), `tools/ui_mod_acl_m4b3_status_e2e.py` (1).

- Обратная замена `2.58.294→2.58.293` восстанавливает pre-bump blob байт-в-байт для `test_q07` и обоих tools; для `settings.py` — merge3-blob; для meta — blob C1 при `→2.58.291` (там же меняется `HEAD`).
- Исторические версии в длинных комментариях не тронуты (обратная замена не оставляет расхождений).
- Runtime: `config.settings.APP_VERSION == "2.58.294"`.
- Строки `release 2.58.294` в комментариях тестов (`test_budget_guardrails`, `test_shop_web`, `test_unified_image_request`) — новый пояснительный текст, не версионный пин.

## 4. Тесты (независимые прогоны, Python 3.12, pytest 9.1.1, node v24.16)

| Набор | Релиз | База `12ad31816` | Новые падения |
|---|---|---|---|
| shop: `test_shop_core`, `test_shop_durable` | **102 passed** | файлов нет | — |
| shop: `test_shop_image_effect`, `test_shop_ui_backend`, `test_shop_union_grants`, `test_shop_web` | **94 passed** | файлов нет | — |
| source-reader/deploy: `test_source_reader_canonical_self_resolution`, `..._turn_resolution`, `..._diagnostic_egress`, `test_evol_source_reader`, `test_smart_c1_...`, `test_smart_corrective_source_reader`, `test_deploy_identity`, `_d4b`, `_d4c` | **288 passed** | — | — |
| action-runtime: 6 файлов + `test_tool_router` | **223 passed** | **223 passed** | **нет** |
| media/image/lp11a: `image_daily_limit`, `unified_image_request`, `image_generation_round1023`, `asap5_image_admin`, `media_readiness_completed_analysis`, `media_download`, `media_integrity`, `media_share`, `media_picker`, `test_lp11a_memory_topics` | **210 passed** | — | — |
| params/menu/JS: `test_param_catalog`, `test_cfg03_param_audit`, `test_frontend_tab_mapping`, `test_budget_guardrails_round1024`, `test_webapp_js_unit`, `test_q07_field_stats` | **161 passed / 22 failed** | **160 passed / 22 failed** | **нет** (имена совпадают 1:1; +1 новый зелёный `test_js_unit_shop_ui`) |
| `python -m tests.routes_contract --check` | **CHECK OK** (основной и shop-манифест) | OK | — |
| `node tests/js/shop_ui_test.js` | **SHOP-UI-OK** | — | — |
| `git diff --check`, `compileall` (12 файлов) | exit 0 | — | — |

22 предсуществующих падения params/menu/JS: 4 × `test_budget_guardrails_round1024`, 2 × `test_cfg03_param_audit` (`test_visible_dead_knobs_are_exactly_documented`, `test_dynamic_consumer_paths_intact`), 3 × `test_frontend_tab_mapping`, 13 × `test_webapp_js_unit`. Дополнительно проверено: 2 «мёртвые ручки» `test_cfg03` — предсуществующее расхождение каталога, не дефект релиза.

## 5. Дрейф пинов `REGISTRY` в 45 файлах (F1)

Факт: 45 тестовых файлов содержат `len(pc.REGISTRY) == 676`; фактически реестр **692** (ровно +16: 15 `shop.products.*` + `SHOP_PAYLOAD_SECRET`; удалённых ключей нет). На выборке 15 из 45 файлов (21% объёма, 492 теста): релиз **27 failed / 465 passed** против базы **11 failed / 481 passed** — **ровно 16 новых падений**, все — счётчики каталога (`assert (693-1) == 676` и производные), ни одного продуктового.

**Решение: НЕ блокирует этот релиз, фиксируется как follow-up.** Обоснование: в репозитории нет CI и нет документированного full-suite гейта (`.github/workflows` отсутствует); базовая линия уже красная на 22 несвязанных тестах; новые падения — только устаревшие точные пины, само поведение продукта не затронуто.

**Точный минимальный фикс:** в 45 файлах заменить `len(pc.REGISTRY) == 676` на `== 692` (по одной строке), либо вынести единый `EXPECTED_REGISTRY_SIZE` из `tests/`-хелпера; предпочтительно второе, чтобы следующий `+N` не повторил дрейф. Список файлов: `test_budget_data_repair_round1024`, `test_budget_global_toggle_round1024`, `test_budget_settings_round1019`, `test_cfg02a_image_quota_ui`, `test_decision_making_round1026`, `test_help_guide_round1014`, `test_image_context_memory_round1026`, `test_mca10a_random_source_block_c_round1037`, `test_mca10b_random_applications_block_d_round1041`, `test_mca17c_invariants_round1047`, `test_mca19_block_f_round1043`, `test_memory_lookup_round1026`, `test_round106_ia_smoke`, `test_self_reflection_provider_round1014`, `test_settings_persistence_round1014`, `test_summary_asap21_prefilter_removal`, `test_summary_asap2_miniapp_round1027`, `test_summary_deploy_round1026`, `test_summary_fact_package`, `test_summary_l1_clusterizer`, `test_summary_l2_writer`, `test_summary_logging_runid`, `test_summary_publish_integration_round1026`, `test_summary_test_run`, `test_telegram_reactions_round1026`, `test_tool_chains_round1026`, `test_tool_coordinator_round1026`, `test_ui_verbilizer_tabs_round1023`, `test_webapp_f11_round1025`, `test_webapp_f4_round1025`, `test_webapp_f5_round1025`, `test_webapp_f7_round1025`, `test_webapp_f9_round1025`, `test_webapp_hotfix7/8/9/10_round1025`, `test_webapp_round1010/1011/1012/1013/1014/1020/1026_polygon/109_ui`.

## 6. Цена, включение и витрина (F2)

**Фактический каталог без настроек** (реальный `ShopCatalog()`, не стаб):

| Товар | price_state | тарифы | enabled |
|---|---|---|---|
| `personality` | configured | 1ч 10 ★, 6ч 25 ★, 24ч 50 ★, 7д 150 ★ | True |
| `avatar` | configured | 1ч 5 ★, 24ч 15 ★ | True |
| `task`, `moderation`, `personality_vote` | missing | — | True |
| `image_generation` | **missing** | — | True |

**Заводская цена для `image_generation` не требуется и не должна засеваться.** Спецификация `plans/current_task.md` v0.6 §3.1 задаёт каталог из пяти товаров, `image_generation` в нём нет; §16 стартовых цен для него не даёт и прямо запрещает неявное списание («в рабочей — явный тариф владельца либо объявленный редактируемый default … никакого неявного списания»). Заводские тарифы личности и аватара релиз **применяет** (см. таблицу), т.е. правило «готовая функция включена при первом деплое» для специфицированных товаров выполнено.

**Но:** продать `image_generation` на этом релизе нельзя, и не только из-за цены.
1. Три ключа объявлены в `services/shop_catalog.py::SHOP_SETTING_KEYS` («дублируется в param_catalog для UI/миграции»), но в `services/param_catalog.py::_SHOP_PRODUCTS` их **нет**. `POST /api/config` на неизвестный ключ отвечает **422 `неизвестный ключ`** (`_post_config_global`), `/api/config/params-meta` их не отдаёт, отдельного admin-эндпоинта цен нет. Значит шаг включения из очереди «set `shop.products.image_generation.price_xtr`/`enabled`» **невыполним** через штатную поверхность без правки кода.
2. Mini App не умеет передать prompt: `requires_target = spec.key in TARGET_SCOPED_PRODUCTS` (только moderation/vote), `shopTargetPayload` собирает лишь `action/target_user_id/message_id/proposal`, поля prompt нет. Сервер при этом корректен: `evaluate` даёт `TARGET_UNAVAILABLE` и `can_purchase=False` (проверено в `shop_catalog.py:852-858`), кнопка «Покупка недоступна». **Подтверждаю: витрина обязана передавать `target={"prompt": ...}`, и сейчас покупка без него блокируется на сервере и в UI.**
3. Telegram-путь `/shop buy image_generation prompt=…` разбор prompt имеет (`handlers/shop.py::_parse_shop_args`), но упирается в `price_missing`.
4. `RolesAccessPort.snapshot` возвращает `allowed=True` без явной проверки членства в чате из `X-Chat-Id` (INT-1 из `shop-web-review-r1.md` r3). Пока нет ни цены, ни секрета — недостижимо; при включении продаж это обязательный предусловие.

**Итог:** цена `image_generation` — законно owner-configured, но релиз **не делает её настраиваемой**; включение продаж требует follow-up: (а) добавить `("image_generation", "Генерация картинки")` в `_SHOP_PRODUCTS` (или отдельный admin-эндпоинт цен), (б) поле prompt + `requires_target` для `image_generation` в Mini App, (в) проверка членства/прав по `X-Chat-Id`, (г) `SHOP_PAYLOAD_SECRET` ≥16 байт и явная цена владельца. До этого деплой обязан оставаться sales-closed, что код обеспечивает сам.

## 7. Откат

- **Код-онли:** `git checkout -B release/2.58.294 12ad31816 && systemctl restart admin_bot`. Проверено: старый код на БД v53 стартует, `user_version` остаётся 53, shop-таблицы не читаются и не мешают.
- **Схема (если когда-нибудь понадобится):**
  `DROP TABLE IF EXISTS shop_refund_tx_bindings; DROP TABLE IF EXISTS shop_idempotency; DROP TABLE IF EXISTS shop_ledger; DROP TABLE IF EXISTS shop_order_events; DROP TABLE IF EXISTS shop_orders; DELETE FROM schema_migrations WHERE version=53; PRAGMA user_version = 52;`
  Индексы удаляются вместе с таблицами. До выполнения — штатная pre-migration копия БД.

## 8. Live-stage checklist для DevOps

1. **Identity/version:** прод HEAD == `864988524` (или релизный тэг), tree `74f15f4d3d806f7c3c51a19a045c0aeda6b81445`, `APP_VERSION 2.58.294` в `/healthz` и `/api/status`; unit `active/running`, `NRestarts=0`.
2. **Схема 52→53:** `user_version` 53, `schema_migrations` ровно одна строка `53/shop_durable_v53`, 5 shop-таблиц и 10 индексов, повторный рестарт — no-op, pre-migration backup на месте.
3. **Секрет:** `SHOP_PAYLOAD_SECRET` ≥16 байт в `.env` (не логировать). Признак успеха в журнале: `[shop] durable service ready | migration=53`; при отсутствии секрета журнал даст `[shop] durable service unavailable`, а витрина — `service_unavailable` (это ожидаемое fail-closed, не «зелёный» деплой).
4. **Регистрация маршрутов/контролов:** `python -m tests.routes_contract --check`; `/api/shop/catalog|orders|admin` в served OpenAPI; предупреждение `[shop] no effect handlers registered` отсутствует (image-исполнитель зарегистрирован).
5. **Журнал:** ERROR/CRITICAL/Traceback/ImportError/`client has been closed`/HTTP 500 = 0; одна строка миграции v53; никаких `[shop] … failed`.
6. **Диск:** `python manage.py disk audit`, затем `python manage.py disk cleanup --apply` (keep=2), свободное место до/после; pre-migration копия не удаляется, пока релиз не подтверждён.
7. **Сохранность настроек:** `bot_settings` (кол-во строк, md5, `max(updated_at)`) и `.env` без изменений.
8. **Живые проверки:**
   - Telegram: `/shop` — витрина из 6 товаров, у `image_generation`/`task`/`moderation`/`personality_vote` видно «Цена не задана», у `personality`/`avatar` — стартовая лестница, но «недоступно: нет исполнителя»; `/shop buy personality` → отказ без списания.
   - `authorized_unpaid` (zero/admin): если цена 0 достижима через scoped-настройку тестового чата — проверить, что заказ создаётся без invoice/charge и с `authorization_source=zero_price`; иначе честно зафиксировать `price_missing` как ожидаемое.
   - **Source-reader:** один реальный ход в «Тестовой» → ответ использует `provider=local_snapshot`, 0 сетевых вызовов (журнал/`self-diagnosis`), ложное «deployed SHA совпадает» больше не появляется.
   - Mini App: карточка «Магазин» на «Статусе» → `#/shop`, 6 карточек, «Покупка недоступна», ошибок в консоли нет.
   - **Реальные Stars не запускать:** цена `image_generation` не задана и не может быть задана этим релизом.

## 9. Находки

| ID | Severity | Статус | Ожидаемое | Фактическое | Влияние |
|---|---|---|---|---|---|
| F1 | medium | follow-up (не блокирует деплой) | Полный suite не должен получать новых красных от релиза | 45 файлов с `REGISTRY == 676` дают новые падения при полном прогоне | Шум в будущих прогонах; продуктовое поведение не затронуто. Фикс: 676→692 (или общая константа) |
| F2 | medium | **блокирует включение продаж**, не деплой | Штатно задать цену/enabled `image_generation` и передать prompt из Mini App | Ключей нет в `param_catalog` (`/api/config` → 422); в UI нет поля prompt; членство по `X-Chat-Id` не проверяется (INT-1) | Товар нельзя продать ни в Mini App, ни в Telegram; шаг enablement из очереди неисполним без правки кода |
| F3 | low | follow-up | `.env.example`: «счета не создаются» | Без секрета не создаётся весь shop-сервис, витрина `service_unavailable` | Только формулировка; поведение fail-closed корректно |

Не блокирующие наблюдения по сборке: meta-файл `HEAD (short) 9402c21ae` унаследован от C1 и не сверялся с фактическим коммитом (документ провенанса); 22 предсуществующих падения params/menu/JS и 2 «мёртвые ручки» `test_cfg03` к релизу отношения не имеют.

## 10. Что осталось непроверенным

- Реальные Telegram Stars (invoice/pre-checkout/payment/refund) не запускались: нет цены и секрета, реальные списания без отдельного разрешения не делаются. Денежный путь подтверждён unit/integration на fake-провайдере, не живой оплатой.
- Живой production-деплой не выполнялся (это задача DevOps по чек-листу §8).
