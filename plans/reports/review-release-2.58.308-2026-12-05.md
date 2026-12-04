# Независимое ревью релиза Adminbot 2.58.308

- **Кандидат (freeze):** `9c4caa67e4624da74f76ff4beec73e6c13bf3000` (ветка `release-2-58-308`)
- **База:** `8fcc95279c769c00c178419557255c1d13d8dc97` (2.58.307, production)
- **Ревьюер:** независимый Reviewer subagent, 05.12.2026
- **Метод:** собственное чтение точного diff и реальных call sites, пересчёт печатей и аудита кодом, targeted/broad прогоны на кандидате и на базе в одной и той же рабочей копии (detached checkout), независимые probes (SQLite-хранилище панели, реальный JS-метод Mini App). Код, тесты и общие планы не изменялись.

## Вердикт: APPROVED_FOR_DEPLOY

Блокирующих дефектов в рамках контракта релиза не найдено. Состав кандидата совпадает с заявленным, версия и печати согласованы, удаление лексических механизмов реально, pre-payment clarification не создаёт заказ/счёт до плана, delivery shape берётся из валидированного L1-плана, новых искусственных лимитов нет, схема не меняется. Остались только неблокирующие наблюдения и честно обозначенные непроверенные live-участки (см. ниже); деплой и postdeploy-identity проверяет DevOps, здесь они не заявляются.

## 1. Состав и целостность merge

- `git rev-list --parents`:
  - `9ac527699` ← `8fcc95279` + `ec0adb85d`;
  - `466ee7b31` ← `9ac527699` + `2614b366e`;
  - `c9de978e2` (bump) ← `466ee7b31`; `9c4caa67e` (отчёт сборки) ← `c9de978e2`.
  Родители ровно те, что заявлены; лишних коммитов между базой и freeze нет.
- `git diff --stat 8fcc95279..9c4caa67e` = **55 files changed, 2644 insertions(+), 891 deletions(-)**; удалений/переименований продуктовых файлов нет (`git diff --diff-filter=DR` пуст).
- Payload merge не изменён разрешением конфликтов:
  - `git merge-tree --write-tree --no-messages 8fcc95279 ec0adb85d` → `43e0a0d90…`; фактическое дерево merge1 `0675e116d…`; `git diff 43e0a0d90 0675e116d` — только снятие conflict-маркеров в 5 файлах (docs/prompt-versioning-contract.md, services/prompt_registry.py и 3 pin-тестах). Содержательно взята базовая сторона пинов/комментариев и сохранены дельты ветки (delivery shape, LEXR-1); финальный пин пересчитан bump-коммитом.
  - `git merge-tree --write-tree --no-messages 9ac527699 2614b366e` → `5e5b4c683…`; фактическое дерево merge2 `ecb59c714…`; `git diff 5e5b4c683 ecb59c714` — только `handlers/shop_panel.py` и `services/shop_panel.py`. Разрешение сохранило **базовый** `confirm_data` с ценой и `confirmation_fingerprint` (editable-preview не откатан) и добавило branch-часть (`notice`, `allow_confirm`, `awaiting_clarification`).
- `git diff --check 8fcc95279..9c4caa67e` — OK; conflict-маркеров в дереве нет.

## 2. Версия

- `config/settings.py:3621`: `APP_VERSION = "2.58.308"`.
- `git grep -c "2.58.308" 9c4caa67e -- . ":!plans" ":!tests" ":!tools"` → `config/settings.py:1`, `services/prompt_registry.py:2` (обе — lineage-комментарии, не объявления версии). В продуктовых путях иной версии нет.
- `git grep "2.58.307" 9c4caa67e -- . ":!plans" ":!tests"` → только два комментария истории в `services/prompt_registry.py` («… on the 2.58.307 merged registry», «… byte-identical to 2.58.307»), что соответствует смыслу (прежняя линия, а не остаток версии).
- Bump-коммит `c9de978e2` дополнительно обновил docs/prompt-versioning-contract.md, param-registry meta, prompt_registry и version-зависимые тесты/tools.

## 3. Печати/пины (пересчитаны независимо)

```
python -c "import services.prompt_registry as pr; ..."
set        2ab692443855
const      2ab692443855
seal_diff  {}
l1         fac:1d3fac099fb2(l1-planner-explicit-form)
shop       fac:02654a5d4149(shop-task-plan-05)
texts      117
```

- База (`8fcc95279`): `factory_set_fingerprint() == e7526810f638`, `seal_integrity() == {}`; сравнение карт 117 фабричных текстов кандидата и базы: `added=[]`, `removed=[]`, `changed=['direct.base.l1_planner']` — «all other canons byte-identical to 2.58.307» подтверждено независимо.
- `git diff ec0adb85d..9c4caa67e -- services/chat_prompts.py` — **пусто** (канон ветки не изменён при сборке).
- Пины `1d3fac099fb2` (l1-planner) и `02654a5d4149` (shop.task_plan) совпадают с фактическими печатями; `FACTORY_REVISION_SEALS` согласованы с `seal_integrity()=={}`.
- JSON-схема L1 после вставки двух полей парсится как валидный JSON; `delivery_shape`/`reply_to_part` — последние ключи, замена ровно одна.

## 4. Удалённые символы и лексика

- `git grep -n -E 'MAX_DELIVER_MESSAGES|explicit_form_override|build_tool_plan|tool_plan_enabled|DIRECT_TOOL_PLAN_ENABLED|explicit_separate_messages|resolve_tool_name|_fetch_steps_policy' 9c4caa67e -- . ":!plans" ":!tests"` — **0 совпадений** в production-коде.
- `hasattr`-проверки: у `services.response_extent` нет `build_tool_plan`/`tool_plan_enabled`/`resolve_tool_name`/`explicit_form_override`/`explicit_separate_messages`/`CAPABILITY_TOOLS`/лексических `_EXPLICIT_*_RE`, `_TOOL_HINT_RE`, `_MULTI_READ_RE`, `_URL_STRIP_RE`; `L1Plan` не имеет `form_override`/`effective_extent`/`apply_form_override`.
- `CAPABILITY_TOOLS` остался только как законный реестр `services/direct_capabilities` (его использует `handlers/checkup.py`), реестр `response_extent` не дублируется.
- В добавленных строках production-кода нет новых `re.compile/search` и нет новых числовых капов (`MAX_*`, `limit=`, срезов инструкций); `managed_directives._split_separate_messages` подтверждён без cap и без silent truncation.
- Единственный новый «словарь» — `_TASK_TEXT_KEYS` (`text/source_text/core_text/description/prompt`) в `services/shop_service.py`, формальный набор алиасов payload, буквально совпадающий с `shop_catalog.normalize_product_payload` (:808); смысл текста он не интерпретирует.

## 5. Схема и совместимость

- `services/database.py` байт-идентичен базе: `afd16c5dbf6e4eee6033b45f0888783196693fe2` (и там, и там).
- В diff нет добавленных `CREATE/ALTER/DROP TABLE|INDEX`, `SCHEMA_VERSION=`, `MIGRATION_STEP` (проверено grep по добавленным строкам).
- `DIRECTIVES_SCHEMA_VERSION=54`, `ACTION_GRANTS_SCHEMA_VERSION=52`, `SHOP_CLAIMS_SCHEMA_VERSION=59` — соответствующие файлы не менялись.
- Новая стадия панели `awaiting_clarification` не требует DDL (в `shop_panel_drafts.stage` нет CHECK): durable-совместимость проверена probe с реальным `SQLitePanelDraftStore` — сессия создаётся, читается, по TTL переходит в `expired`, `claim_confirm` на ней = `False`.
- Backward/forward: `services/shop_task_effect.py` уже в 2.58.307 читает `terms["plan"]` и `target["plan"]` (D4 seam), поэтому замороженный pre-payment план переиспользуется и при откате на 2.58.307. Откат code-only на `8fcc95279` возможен (DDL 0); prompt-канон откатывается существующей ступенью `ACTIVE -> SC13 -> SC12 -> SC0`, схема/данные не затрагиваются.

## 6. Тесты (точные прогоны в этой копии)

Новые/изменённые контрактные файлы:

| файл | результат |
|---|---|
| `tests/test_plan_delivery_shape_2026_12_04.py` | 22 passed |
| `tests/test_lexical_intent_removal_2026_12_04.py` | 12 passed |
| `tests/test_shop_prepay_clarify_2026_12_04.py` | 15 passed |
| `tests/test_shop_web_prepay_clarify_2026_12_04.py` | 11 passed |

Затронутые области (38 общих файлов: direct/L1/prompt/migrations/seals/shop panel/web/task effects/direct speech/evol + 4 новых контрактных файла из таблицы выше):

- 38 общих файлов: кандидат **894 passed, 2 failed**; база `8fcc95279` — **945 passed, 4 failed** (кандидат удалил тесты снятых лексических механизмов, поэтому общих тестов меньше).
- Два падения кандидата **base-identical**: `test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit` и `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`; оба standalone падают и на базе.
- Base-only 2: `test_asap_fc_voice_l1_decision_profile.py::test_direct_service_l1_payload_gets_profile_from_turn_frame` (test-only fix устаревшей fake-сигнатуры) и `test_prod_agentic_delivery_258302.py::test_accepted_free_at_order_with_duration_delivers_not_cancelled` (нестабилен от порядка: standalone падает и на базе, и на кандидате; в batch на кандидате прошёл, на базе — нет).
- Итого кандидат по этим областям: **954 passed, 2 failed** (894 + 60 новых).
- Совместный прогон `test_asap2_clar_contract` + `test_asap2_telemetry_clar` + speech/model-routing/evol: 184 passed, 2 failed; оба падения — `test_asap2_clar_contract::test_24` и `::test_33`, на базе идентично.
- `tests/test_action_runtime_plan.py` (явный `tool_plan=None` в legacy-пути): 13 passed.
- `tests/test_release_manifest.py`: 19 passed / 1 failed; падение — `WinError 6 DuplicateHandle` в subprocess, воспроизведено недетерминированно и на базе (2 падения из 3), environment-flake, не связано с продуктом. `test_prompt_versioning_enforcement`/`test_soul1_core_version_propagation`/`test_asap5_cover_prompt_manifest`: 54 passed.

Broad (keyword-профиль как в отчёте сборки):

```
python -m pytest tests -q -k "shop or direct or l1 or delivery or prompt or extent or plan or clarify or moderation or vote or grant or lexical"
candidate: 4761 passed, 66 failed, 2 skipped, 2 errors (20673 deselected)
base 8fcc95279: 4709 passed, 67 failed, 2 skipped, 2 errors (20717 deselected)
```

Сравнение множеств падений: **candidate-only = 0**; base-only = 1 (`test_asap_fc_voice_l1_decision_profile::test_direct_service_l1_payload_gets_profile_from_turn_frame` — кандидат исправил устаревшую fake-сигнатуру `_l1_reply_block(..., preserve=)`; продуктовая сигнатура с `preserve` уже была в базе, это test-only maintenance).

Аудит промптов (кодом, не по отчёту): `candidates=86, closed=84, outside=0`; файлов под аудитом 370 (`services` 337 + `handlers` 33) — совпадает с обновлёнными пинами и `docs/prompt-versioning-contract.md`.

## 7. Ключевые проверки по существу

**(а) Pre-payment clarification: 0 заказов/инвойсов до плана и нет refund после оплаты за неполный запрос.**

- `ShopPaymentService.start_purchase` (`services/shop_service.py:717-740`): `_task_target` компилирует/принимает план **до** `create_draft`/`freeze_quote`/`begin_checkout`/`create_invoice`; при `PlanClarificationRequired` исключение уходит до создания заказа.
- Web: `shop_checkout` вызывает `_prepare_task_plan` **до** `_create_order_quote` (`web/api/shop.py:1325-1347`); типизированный `clarification_required`/`plan_unavailable` возвращается без order/invoice. При успехе план кладётся в `terms["target"]["plan"]`.
- Панель: `_handle_confirm` компилирует план до `claim_confirm` и передаёт его в `start_purchase`; `_task_target(precompiled=...)` не вызывает модель повторно; `awaiting_clarification` durable, без кнопки подтверждения, ответ пересобирает план тем же planner, заказ по-прежнему создаётся только по явному confirm.
- Эффект после оплаты: `TaskEffect._resolve_plan` читает замороженный план (`services/shop_task_effect.py:76-105`) и не вызывает compiler; тест с `_ForbiddenCompiler` (0 вызовов) это фиксирует.
- Независимые probes: реальный `SQLitePanelDraftStore` (durable stage + TTL + claim=False); JS-метод Mini App `shopStartCheckout` на реальном `web/app.js` показывает `clarification_required`/`plan_unavailable` в существующем notice и не открывает счёт (временный probe удалён после проверки); `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.

**(б) Delivery shape из плана, не из лексики.**

- Единственный production call site `services/direct_chat_service.py:8300`: `_delivery_separate = _l1.plan_delivery_is_multi(l1_plan)`; `services/direct_l1.py:872-893` читает только `delivery_shape` и требует `source in ("llm","repair")`, иначе `False`.
- Один и тот же текст с `delivery_shape=multi` → 3 сообщения, с `single` → 1; L1 outage/disable/fallback → ровно 1 (fail-closed, задокументировано). Три разных формулировки с `multi` → одинаковый результат, т.е. зависимости от фраз нет.
- Media-предикат — `response_extent.is_media_delivery` (единый helper), `ResponseDocument` больше не блокирует multi; rich/lore/deep-research/media остаются single. Пейсинг/`part_interval_ms` не введён.

**(в) Лимиты.**

- Новых искусственных лимитов нет: удалённые капы не возвращены, в новых строках нет `MAX_/limit=`; per-part durable gate — safety-механизм (реагирует на остановку/выключение между реальными отправками), а не ограничение возможностей.

**(г) Совместимость/откат.**

- Схема не менялась, заказы 2.58.307 читаются (план кладётся в уже поддержанный `terms/target["plan"]`). Откат code-only на `8fcc95279` технически возможен; prompt-канон откатывается существующей ROLLBACK-лестницей (ADR-1013-3), ручные правки владельца не перетираются (точное совпадение байт).

**«Исправленные устаревшие пины» — это тесты, не ослабление продукта.**

1. `tests/test_model_routing_call_sites.py`: фиксированное окно 900 символов заменено сканированием по парным скобкам; проверки `_writer_kwargs = task_call_kwargs("direct.writer")`, `_tool_loop_kwargs`, `**_tool_loop_kwargs` внутри фактического вызова сохранены.
2. `tests/test_speech_p0_core_serious.py`: указатель правил SC12→SC13 и хвост с правила 9; ассерты правил 1–3/7 и новых фраз канона сохранены.
3. `tests/test_asap_fc_voice_l1_decision_profile.py`: устаревшая fake-сигнатура `_l1_reply_block` дополнена `preserve`; продуктовая сигнатура с `preserve` уже была в базе (`git show 8fcc95279:services/direct_chat_service.py`), т.е. это починка mock, а не изменение продукта.

Все три — test-only; ни один продуктовый ассерт не удалён и не ослаблен.

## 8. Что осталось непроверенным (честно)

1. **Live Telegram E2E карточки уточнения** (реальный Telegram Web через штатный gateway/durable profile) в этой среде не запускался. Карточка проверена на уровне handler/markup, durable-хранилища и текстов/кнопок; фактический рендер в клиенте Telegram не наблюдался.
2. **Рендер Mini App** (Playwright/Browser Use) не выполнялся: UI-файлы (`web/app.js`/`index.html`) в кандидате не менялись, новый статус использует существующий notice-путь; он проверен исполнением реального метода `shopStartCheckout` в Node, но не отрисованным браузером.
3. **Финальный канон `1d3fac099fb2` не сэмплирован реальной моделью.** P3.5-доказательство снято на предыдущей ревизии `6e4dab7eb3b5`; для финального предложения правила 8 в evidence честно зафиксирован отказ провайдера (`ReadError`/401) и mock не подставлялся. Это ограничение модельной эмиссии, а не контракта кода; по BOUNDED ACCEPTANCE не блокирует, но требует наблюдения после выката (агентское, не владельческое).
4. Postdeploy-проверки (deployed identity, effective-версия, печати в PG, health, disk) здесь не заявляются — их выполняет DevOps на точном SHA.

## 9. Неблокирующие наблюдения (не влияют на вердикт)

- **RR308-01.** Pre-payment compile привязывает абсолютные времена/`expires_at` плана к моменту подтверждения, а не активации. Для относительных триггеров и tier-сроков оплата через N минут сокращает фактическое окно на N (ограничено резервационным окном заказа ~15 мин); при крайне поздней оплате возможен отказ создания директивы и возврат (финансовая защита цела). Файлы: `services/shop_task_plan.py:432-452` (docstring это признаёт), `handlers/shop_panel.py:1568-1575`, `services/shop_task_effect.py:85-105`.
- **RR308-02.** Web `_prepare_task_plan` при отсутствии `duration_seconds` берёт `spec.default_duration_seconds` (для TASK = 0), тогда как замороженный quote с tiers использует `effective.default_tier_duration`. Для tier-товара TASK, вызванного напрямую через API без duration, интервальный план может быть отклонён pre-payment как несвязанный (без списания); Mini App всегда отправляет выбранный tier. Рекомендация: брать duration из каталога, а не из spec-default.
- **RR308-03.** Pre-payment planner вызывается без оплаты: аутентифицированный пользователь может инициировать модельные вызовы повторными checkout/confirm. В закрытом scope проекта (1–2 чата, TMA-аутентификация) не является блокером; при расширении аудитории потребуется обычный rate-limit на checkout.
- **RR308-04.** Отчёт сборки `plans/reports/release-2.58.308-assembly.md` указывает targeted «2 failed», но в том же наборе base-identical падает и `test_asap2_clar_contract::test_33_...`; broad-числа сборки (4758/63) отличаются от моего прогона (4761/66) из-за окружения/набора — на классификацию «candidate-only = 0» это не влияет, но числа отчёта не воспроизводятся буквально.
- **RR308-05.** `plans/docs/param-registry-round1025.meta.md` сохраняет `HEAD (short): fb6b47c0c` при смене APP_VERSION — историческое провенанс-поле, не влияет на runtime.

## 10. Итог

- Блокеров: **нет**.
- Кандидат: `9c4caa67e4624da74f76ff4beec73e6c13bf3000`.
- Вердикт: **APPROVED_FOR_DEPLOY** (пакет релиза). Фактическая доставка на `192.255.209.205`, проверка deployed identity/effective-версии/печатей/health/disk — за DevOps на этом же SHA; локальный код сам по себе не является доказательством деплоя.
