# Сборка 2.58.294 — магазин (деньги v53 + execution/image effect + витрина), source-reader/deploy identity

**Дата:** 02.12.2026
**Ветка:** `release/2.58.294`
**База:** `12ad31816d363d164f3f7ea2969a8dc92d3dd8d6` (tree `fed8d96502a9499c39206157fe981cb51fe940fb`, deployed 2.58.293, schema v52)
**Product commit:** `8649885242bb0c14ace74ef5bb09c499a94a9d35` (tree `74f15f4d3d806f7c3c51a19a045c0aeda6b81445`)
**Отчёт:** docs-only, этот файл не входит в product commit.

## 1. Кандидаты

| # | Кандидат | Tree | Ревью | База диффа | Product diff |
|---|---|---|---|---|---|
| 1 | `3840f40a3cf4d9e9a25a4f92bfe1b248e7e0f41b` | `f5661ff3` | r3 `61cd5f641` (APPROVED_FOR_RELEASE_PREPARATION) | `bfea4f164` (2.58.291) | 23 файла |
| 2 | `0f51b92a3939c17cc243688d2fab7c930727e423` | `629418b5` | r4 `83bfb452` (APPROVED_FOR_RELEASE_PREPARATION) | `3840f40a3` | 19 файлов |
| 3 | `7f0ca913eeef23f310610217cd512122fb9c0118` | `dd2653ca` | r3 `b1fe2d01c` (APPROVED_FOR_RELEASE_PREPARATION) | `3840f40a3` | 15 файлов |
| 4 | `f4cda1d8cfbc82b78720fb8d1592e02da4545082` | `373be7f3` | r2 `e720daf59` (APPROVED_FOR_RELEASE_PREPARATION) | `12ad31816` | 6 файлов |
| 5 | `d202a8f40bbfb3e5443c41a1c1168a580f3de1a8` | `d05a82bc` | `56e7dfd7c` (APPROVED_FOR_RELEASE_PREPARATION) | `f4cda1d8c` | 8 файлов |

Product diff каждого кандидата = diff его базы до tip **без** `plans/reports/*` (review/assembly-коммиты не применялись). У кандидата 2 диф считался от `3840f40a3`, поэтому execution-цепочка `ee2e80de0` не применена дважды. У кандидата 5 диф от `f4cda1d8c`, поэтому source-reader изменения не применены дважды.

## 2. Union proof

Union путей кандидатов: **57**. В product commit изменено **60** файлов: 57 путей кандидатов − `tests/test_lp11a_memory_topics.py` (subsumed, ниже) + 3 version-only файла + 1 union-пин `tests/test_unified_image_request_round1026.py`.

### 2.1 Файлы одного кандидата

Для каждого пути, затронутого ровно одним кандидатом, финальный blob побайтово равен blob кандидата, кроме файлов с расхождением базы (раздел 2.2). Проверка: `git rev-parse :<path>` == `git rev-parse <candidate>:<path>`; расхождения только в списке 2.2.

### 2.2 Расхождения базы кандидата и release base (three-way)

Кандидаты 1–3 ответвлены от 2.58.291 (`bfea4f164`), release base содержит изменения 2.58.292/293. Три файла сведены three-way; результат сверен с независимым `git merge-tree`:

| Файл | База merge | Результат |
|---|---|---|
| `bot.py` | `bfea4f164`; ours `12ad31816`; theirs `0f51b92a3` | tree `4929c247` → blob совпал с product commit (`c273576a` для C1-merge, финал `5d77d05f` с C2) |
| `config/settings.py` | `bfea4f164` | merge-tree `46d2686f` → blob `258afd07` совпал с product commit |
| `web/app.py` | `3840f40a3`; ours `12ad31816`; theirs `7f0ca913e` | merge-tree `af70fd19` → blob `8e869666` совпал с product commit |

Ручные объединения:

- **`services/database.py`** — конфликт в `migration_steps()` и в конце миграций. Оставлены оба шага: v52 (`action_grants`) и v53 (`shop_durable_v53`) строго по возрастанию; v52-метод и v53-метод сохранены раздельно. Доказательство: diff против release base содержит только shop-добавления (v53, guard, `_migrate_shop_v53`, read-only `get_bot_output_by_content_ref`), diff против `3840f40a3` — только 2.58.293-добавления (v52, `action_grants`, importlib-guard) и тот же C2 read-only метод. Обе стороны присутствуют.
- **`plans/docs/param-registry-round1025.meta.md`** — APP_VERSION взят из release base (далее 2.58.294), HEAD/счётчики — из shop-кандидата (`692`). `python tools/gen_param_registry_round1025.py --check` → CHECK OK (692 == REGISTRY).
- **`tests/test_lp11a_memory_topics.py`** — C1 и 2.58.293 независимо сделали тест head-agnostic и добавили restart-проверку. Финальный blob равен release base: изменение C1 семантически полностью покрыто базой, дублировать helper не нужно.

### 2.3 Файлы, затронутые несколькими кандидатами

| Группа | Файлы | Доказательство |
|---|---|---|
| C1 ∩ C2 (9) | `bot.py`, `handlers/shop.py`, `services/database.py`, `services/shop_catalog.py`, `services/shop_grants.py`, `services/shop_orders.py`, `services/shop_service.py`, `services/shop_store.py`, `tests/test_shop_durable.py` | 7 файлов побайтово = blob `0f51b92a3`; `bot.py`/`database.py` — three-way (2.2) |
| C4 ∩ C5 (5) | `services/deploy_identity.py`, `services/source_reader.py`, `tests/test_deploy_identity.py`, `tests/test_deploy_identity_d4b.py`, `tests/test_source_reader_canonical_self_resolution.py` | все побайтово = blob `d202a8f40` (C5 tip включает C4) |
| C3 web (5) | `web/api/shop.py`, `web/app.js`, `web/app.py`, `web/index.html`, `web/static/app.css` | 4 побайтово = blob `7f0ca913e`; `web/app.py` — three-way (2.2) |

### 2.4 Union-интеграция (только тесты, продуктовое поведение не менялось)

1. **`tests/test_shop_web.py`** — витрина теперь честно перечисляет шестой товар `image_generation` (эффект из кандидата 2). Цена не задана → `price_state=missing`, `price_xtr=None`, `availability=not_configured/price_missing`; checkout остаётся закрытым. Продуктовый ответ не менялся.
2. **`tests/test_unified_image_request_round1026.py`**, **`tests/test_budget_guardrails_round1024.py`** — пины `REGISTRY` 676 → 692 (+15 `shop.products.*` + `SHOP_PAYLOAD_SECRET`), как уже сделано shop-кандидатом в `test_cfg03_param_audit.py`, `test_frontend_tab_mapping.py`, `test_param_catalog.py`.

Без этих правок union давал 3 новых падения (одно — набор товаров витрины, два — счётчик каталога); product-код не менялся.

## 3. Миграция v53

Проверка на настоящей v52-shaped БД (реальные шаги 1..52, затем release-код):

- **A0:** БД формы v52: `user_version=52`, все 5 grants-таблиц есть, shop-таблиц нет.
- **A:** 52→53: созданы `shop_orders`, `shop_order_events`, `shop_ledger`, `shop_idempotency`, `shop_refund_tx_bindings` + 5 индексов; `schema_migrations` содержит ровно одну строку `53 / shop_durable_v53`; строка 52 не дублирована; head=53.
- **B/C:** повторный `initialize()` на той же БД — истинный no-op: книга/схема/`user_version` идентичны, `_migrate_shop_v53` не вызван (wrapper-счётчик = 0).
- **D:** `migration_steps()` — 53 шага, строго возрастающие уникальные версии, head=53, v54 отсутствует.
- **E:** синтетический будущий шаг 54 на 53-БД применён (`version > current`), таблица и книга 54 созданы — правило не пропускает будущий шаг.
- **F:** свежая БД 0→53: сначала grants (52), затем shop (53), книга `[52, 53]`.
- Startup-guard `_guard_shop_requires_grants` остаётся: 53 без v52-таблицы `action_grants` — отказ старта, а не молчаливая дыра.

DDL только v53 (5 таблиц / 5 индексов, `CREATE ... IF NOT EXISTS`); v54 нет; существующие таблицы не меняются.

## 4. Версия 2.58.294

Метод: `bytes.replace(b"2.58.293", b"2.58.294")` по 5 файлам; предварительно проверено, что `2.58.294` в них отсутствует.

| Файл | Вхождений | Pre-bump blob | Обратная замена восстанавливает blob |
|---|---|---|---|
| `config/settings.py` | 1 | `258afd07` | да |
| `plans/docs/param-registry-round1025.meta.md` | 1 | `efbabb59` | да |
| `tests/test_q07_field_stats.py` | 3 | `50f94284` | да |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 | `077600f1` | да |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 | `d22c52c5` | да |

Итого **5 файлов / 9 вхождений**; `git diff` по ним — 9 удалённых / 9 добавленных строк, каждая пара отличается только версией. Исторические версии в отчётах/evidence не переписывались.

## 5. Тесты

Прогоны на release (`8649885`), сравнение с чистым `12ad31816` (архив базы, `PYTHONPATH` базы). Python 3.12, pytest 9.1.1.

| Набор | Release | База | Падения по именам |
|---|---|---|---|
| Shop: `test_shop_core`, `test_shop_durable`, `test_shop_image_effect`, `test_shop_ui_backend`, `test_shop_union_grants`, `test_shop_web` | **196 passed, 0 failed** | файлов нет (новые) | — |
| Source-reader/deploy: `test_source_reader_canonical_self_resolution`, `test_deploy_identity`, `test_deploy_identity_d4b`, `test_deploy_identity_d4c`, `test_diagnostic_probes`, `test_source_reader_turn_resolution` | **222 passed, 0 failed** | — | — |
| Action-runtime + tool_router (6 `test_action_runtime_*.py` + `test_tool_router`) | **223 passed, 0 failed** | — | — |
| Media/image (19 файлов, включая `test_image_daily_limit_round1026`) | **544 passed, 8 failed** | база: те же 8 asap5 | **идентичны** |
| Params/menu/JS-contract: `test_param_catalog`, `test_cfg03_param_audit`, `test_frontend_tab_mapping`, `test_lp11a_memory_topics`, `test_budget_guardrails_round1024`, `test_webapp_js_unit` | **160 passed, 22 failed** | 159 passed, 22 failed | **идентичны**; +1 passed `test_js_unit_shop_ui` (C3) |

**Предсуществующие падения (идентичны на базе, name-for-name):**

1. 8 × `test_asap5_integration_w3.py::TestNostalgiaProvenance::{test_d01_spontaneous_appropriate_memory, test_d02_unexpected_but_meaningful_association, test_d03_random_fact_without_false_link, test_d05_old_local_meme_section, test_d06_participant_fact_labelled, test_d09_meaningless_ending_not_censored, test_d13_published_memory_not_reproposed, test_d14_active_conversation_scenario_a}`.
2. 22 × params/menu/JS: 4 × `test_budget_guardrails_round1024` (`test_modules_menu_composition_frozen`, `test_budget_card_reuses_existing_tab_not_new_menu_item`, `test_js_budget_card_toggle_pinned`, `test_python_flag_and_js_toggle_are_same_key`), 2 × `test_cfg03_param_audit` (`test_visible_dead_knobs_are_exactly_documented`, `test_dynamic_consumer_paths_intact`), 3 × `test_frontend_tab_mapping` (`test_matrix_nav_grouping_markers`, `test_access_windows`, `test_no_old_section_labels_in_web`), 13 × `test_webapp_js_unit` (routing/round1021/1024/1025/ur-f JS-юниты). На базе — те же имена.

## 6. Статические и контрактные проверки

- `python -m compileall -q bot.py handlers services web tests` → OK.
- `git diff --check` (staged product) → 0.
- `create_app` route registration: 5 shop-роутов (`/api/shop/catalog|checkout|orders|orders/{id}|admin`) + 2 action-control (`/api/action-control/stop|clear`).
- `python -m tests.routes_contract --check` → **CHECK OK** для `routes_contract.json` и `shop_routes_contract.json`.
- Node JS: `qrng_p4_random_ui_test.js` OK, `round1024_budget_toggle_test.js` OK, `round1024_image_module_test.js` OK, `shop_ui_test.js` OK; `round1021_ui_audit_test.js` падает одинаково на базе и релизе (assert на строке 152, pre-existing).
- Запрещённые области: в product commit нет `plans/reports/*`, нет изменений `prompts/`, `media/`, `requirements*`; новых settings-значений, кроме `SHOP_PAYLOAD_SECRET` (default `""`, fail-closed), нет; DDL только v53.

## 7. Enablement-факты (зафиксировать, не реализовывать)

- `shop.products.image_generation.price_xtr`: значение **не задано**; ключа нет в `param_catalog`/settings/env — товар честно `price_missing`, `not_configured`, продажа невозможна.
- `shop.products.image_generation.enabled`: значение **не задано**; `_read_bool(..., default=True)` → эффективно включён, но без цены товар не продаётся. Ключ также не зарегистрирован в каталоге параметров.
- Storefront/Mini App prompt target: checkout image-товара требует `target={"prompt": ...}`; `_parse_shop_args` уже принимает многословный `prompt=`, `context_for_order` восстанавливает prompt, но витрина/Mini App пока не передают prompt-target — отдельная enablement-работа.
- Image-pack/credit ledger и free-quota интеграция: **не входят** в этот релиз (отдельная работа).
- Остальные товары (`personality`, `task`, `moderation`, `personality_vote`, `avatar`): исполнителей эффектов нет, `_shop_effects` доступен только `image_generation`; остальные должны оставаться недоступными с причиной. UI-продажа — отдельная работа.

## 8. Откат

- Код: `12ad31816` (deployed 2.58.293, tree `fed8d965`) / release-коммит `5a2d1485c`. Branch `release/2.58.294` не запушен.
- Миграция: v53 аддитивна; старый код таблицы `shop_*` не читает, `user_version=53` ему не мешает. Полный откат схемы: `DROP TABLE shop_idempotency; DROP TABLE shop_ledger; DROP TABLE shop_order_events; DROP TABLE shop_orders; DROP TABLE shop_refund_tx_bindings; PRAGMA user_version = 52;` (перечислено в docstring `_migrate_shop_v53`).
- Данные v52 grants не затрагиваются.

## 9. Остаточный риск / ограничения

1. **Каталожные пины вне gate-набора:** 45 тестовых файлов всё ещё содержат `len(pc.REGISTRY) == 676` (round-specific тесты, не входившие в проверяемый набор). На release они дадут красный, если запускать полный suite; это следствие +16 ключей shop-кандидата, а не product-дефект. Механический бамп 676→692 по 45 файлам не выполнялся (вне заявленного scope) и должен быть сделан перед любым full-suite гейтом.
2. 22 + 8 предсуществующих падений (раздел 5) не связаны с релизом и идентичны базе.
3. Live Telegram/Stars E2E, реальный pre-checkout и production-наблюдение не выполнялись: сборка локальная, deploy не производился. Все денежные пути проверены unit/integration-тестами с fake provider/Telegram/refund API.
4. Enablement (раздел 7) не реализован по условию задачи.

## 10. Готовность

Product commit `8649885` (tree `74f15f4`) собран из пяти одобренных кандидатов, union доказан побайтово/merge-tree, миграция v53 проверена на v52-shaped БД, версия 2.58.294 с обратимой заменой, заявленные наборы тестов без новых падений (все падения совпадают с базой по именам). **Готово к независимому assembly review в заявленном scope**; единственный несётный остаток — пины 676 в 45 файлах вне проверяемого набора (раздел 9.1).
