# Review R2 — commercial corrective (quota offer, registry fixtures, long payload, refund hook)

**Кандидат (product):** `043ab91eb005b0e4cc6db1beb743dcf57f711aea`, tree `49d772ea222fd792be4b1857762e012e1d6ebe06`.
**Evidence-коммит:** `73595e472` (docs-only, обновлённый assembly).
**База:** `47d399e2257c8e152bd80a901960d116de2223a0`; merge-base подтверждён.
**Предыдущий кандидат:** `582e958f5` (review r1, NEEDS_FIXES).
**Схема:** v53 → v56 (`image_credits_v56`), без изменений в r2.
**Вердикт:** **NEEDS_FIXES** — один остаточный тестовый regression (не продуктовый), всё остальное из r1 исправлено и независимо подтверждено.

## 1. Точность и объём r2

- `git log`: `73595e47` (docs) → `043ab91eb` (fix) → `ac52cfae2` (review r1) → `77a801c5` → `582e958f5` → `47d399e2`.
- Дерево `043ab91eb` = `49d772ea…`; рабочее дерево чистое.
- Все изменения от базы — только `services/`, `tests/`, `plans/`; `web/`, `handlers/`, `bot.py` не тронуты.
- Дельта r1→r2: `capability_registry.py` (+1 строка), `image_credits.py` (+91), `image_generation.py` (4), `param_catalog.py` (2), `shop_context.py` (7), `shop_store.py` (+12), фикстуры/TSV/meta/screen-map и тесты.
- `git diff --check` — чисто; `compileall` — 0; `routes_contract --check` — OK ×2.

## 2. Проверка B1 (quota_exhausted → предложение пакета)

- `_FAILURE_CODE_BY_REASON["quota_exhausted"] = "quota_exhausted"`; `image_denial_details` принимает оба reason; добавлены `_REASON_CLASS_BY_REASON` и `_IMAGE_REASON_TO_CODE`.
- Независимый прогон: `failure_code_for_reason("quota_exhausted") == "quota_exhausted"`,
  `failure_message_for_reason` → `message.image_failure.quota_exhausted` (не `unknown`);
  `image_denial_details` для `quota_exhausted` содержит `Ещё 3 генераций … /shop buy image_generation`.
- E2E-тест `test_quota_exhaustion_offer_purchase_and_resume`: free-квота исчерпана → `start_purchase`
  создаёт `ZERO_PRICE` заказ с `pack_size=3` и `resume_prompt` → реальный worker `DELIVERED` →
  resume генерирует/доставляет ровно один раз (`generate=1`, `send=1`) → баланс `3 → 2` (списан
  ровно один кредит). Тест входит в 38/247 и проходит.
- Примечание: `tool_router` по-прежнему добавляет строку сброса суточной квоты только для
  `reason == "budget"`; для кредитов это не нужно (нужна подсказка пакета, она добавляется через
  `image_denial_details`). Поведение корректно.

## 3. Проверка B2 (каталог 700 / фикстуры / артефакты)

- Реестр 700; переэмитированы `tests/fixtures/round1025/catalog_baseline.json` (700, +5 ключей),
  `f8_baseline.json` (700/299), `plans/docs/param-registry-round1025.tsv` (+5 строк),
  `.meta.md` (700/299), `screen-map-round1025.md` (новые ключи получили места, registry-only пуст).
- `python tools/gen_param_registry_round1025.py --check` → **CHECK OK: реестр 700 == REGISTRY,
  карта полна, R17-чисто, TSV/map идемпотентны**.
- Хардкод `294`/`695` в релевантных сервисах/тестах/артефактах удалён (grep: остались только
  исторические упоминания в несвязанном архитектурном документе).
- Каталожный набор (5 файлов: `test_ia_inventory_round1025`, `test_round1025_f8_registry`,
  `test_cfg03_param_audit`, `test_settings_persistence_round1014`, `test_frontend_tab_mapping`):
  **7 failed / 97 passed** — ровно тот же набор, что на базе `47d399e2` (3 JS-маркера `web/app.js`,
  2 consumer-coverage, `rag_block_cap`, `no_orphan_tabs`). Новых красных в этом наборе нет.

## 4. Проверка B3 (длинный payload)

- `ShopContextProvider._typed_target` для `PAYLOAD_PASSTHROUGH_PRODUCTS` использует
  `normalize_product_payload` (без 256-символьного лимита) и возвращает `(params, True)`.
- Независимый прогон: personality-quote с текстом **1980 символов** → закрытие/переоткрытие
  `SQLiteShopStore` → `context_for_order()` восстанавливает текст полностью (`eq=True`).
- Новый тест `test_long_payload_survives_start_purchase` (>1700 символов) проходит: `payload.text`
  в quote равен исходному, заказ `AUTHORIZED_UNPAID`.

## 5. Проверка N1/N2/N4/N6

- **N1:** описание `billing.image_pack_price_xtr` теперь «NULL/отсутствие = бесплатно»; ложное
  «Заводское значение 25» удалено.
- **N2:** добавлен `reconcile_stale_reservations(older_than_seconds=…)`; независимый прогон:
  освобождает зависшие `reserved` один раз (повтор = 0), paid-юнит возвращается
  (`available` восстановлен), повторный `commit` после release = `False` (двойного debit нет).
  **Остаётся неблокирующий пробел:** у функции нет production-вызова (нет расписания/сверки),
  поэтому реально зависшие резервы сами не освобождаются — нужен штатный вызов из существующей
  сверки/админ-операции.
- **N4:** подтверждённый полный refund вызывает `image_credits.revoke_order_credits_sync()` из
  `_finalize_confirmed_refund` (оба места вызова). Независимый прогон: 3 кредита, 1 in-flight
  резерв → refund freeze=3, `paid_available=0`; последующий commit in-flight не возвращает
  доступность (`0`), release тоже. Формула `frozen = quantity − consumed − revoked` намеренно
  консервативна: возвращённый лот не «оживает»; уже доставленные единицы не откатываются.
- **N6:** добавлен тест `test_cover_generation_does_not_touch_personal_credits`; cover-путь не
  вызывает `reserve_credit` (monkeypatch `boom`), генерация обложки проходит. Проходит.

## 6. Тесты и QA кандидата

| Набор | Результат |
|---|---|
| 8 shop-файлов | **247 passed** |
| `test_shop_image_credits.py` | **38 passed** |
| Каталожные 5 файлов | **7 failed / 97 passed** — идентично базе |
| `gen_param_registry_round1025.py --check` | **CHECK OK (700)** |
| `compileall` / `routes_contract --check` / `git diff --check` | 0 / OK ×2 / чисто |
| Целевой image/capability-набор (10 файлов) | **300 passed, 1 failed** (см. F1) |

## 7. Найденная проблема

**Блокирующая (тестовая, не продуктовая)**

- **SHOP-CRED-R2-F1** — `tests/test_soul1_capability_fallbacks.py::test_budget_lifecycle_once_per_intent`
  падает на кандидате (`TypeError: spy_commit() got an unexpected keyword argument 'entitlement_id'`),
  на базе `47d399e2` — зелёный. Причина: r1 добавил в `_commit_or_release` параметры
  `entitlement_id`/`entitlement_db`, а тестовая заглушка принимает старую подпись. Продукт ведёт
  себя корректно; сломан guard инварианта «одно намерение — один commit, ноль release» для
  legacy-пути. Ожидалось: тест-заглушка принимает новые kwarg (или `**kwargs`), набор зелёный.
  Фактически: 1 новый красный тест, не входящий в заявленный base-red набор. Исправление — одна
  строка в тесте; повторно проверять только этот файл и impacted-инвариант.

**Неблокирующие**

- **N2** — `reconcile_stale_reservations` не подключён к штатной сверке (функция+тест готовы).
- **N5** — `web/api/shop.py` не учитывает admin-bypass и сохраняет мёртвую ветку `price_missing`
  (UI-lane); UI-тексты/Mini App не входят в этот кандидат.
- Реальный Telegram/Stars invoice, платёж, refund, Mini App и живой `/shop` в «Тестовой» не
  проверялись: в кандидате нет реальных списаний (цена по умолчанию free). После деплоя нужен
  живой E2E бесплатного пакета и (при ненулевой цене) официальная test environment Stars.
- Широкий набор «599/14» полностью не перепрогонялся (сервер прерывал длинные прогоны);
  проверены shop/credits/каталог и 10 image/capability-файлов, где и найден F1.

## 8. Итог

B1, B2, B3 и N1/N4/N6 исправлены и независимо подтверждены; r2-кандидат `043ab91eb` **заменяет**
`582e958f5` для сборки релиза. Остаётся один новый красный тест из-за устаревшей тестовой
заглушки (F1) — он не меняет продуктовое поведение, но нарушает требование «без новых падений»
и должен быть исправлен до release preparation. После правки F1 кандидат пригоден к сборке;
блокирующих продуктовых дефектов не осталось.

*Проверка выполнена по точному кандидату `043ab91eb`; правки продукта не вносились.
Evidence-коммит этого отчёта — отдельный docs-only коммит.*
