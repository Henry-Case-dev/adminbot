# Release 2.58.295 — независимое assembly-ревью

- **Product commit:** `47d399e2257c8e152bd80a901960d116de2223a0`
- **Tree:** `5642488029f9328a74019ae98faad2b5d94d74c2`
- **Ветка:** `release-2-58-295` (docs-only assembly `8a5386a629dd028d8c94aa16e0025801d6ffd445`)
- **База:** `8649885242bb0c14ace74ef5bb09c499a94a9d35` (deployed 2.58.294, schema v53)
- **Кандидаты:** `6976625bc4799f9fa7af17498a776fbe74656c8f` (shop enablement + финальный пин 695), `c4ec66433de82e9484a566105b3d9db18ff0b929` (evidence policy source-first)
- **Вердикт:** **APPROVED_FOR_DEPLOY**

Проверялся фактический product-коммит и его родители в отдельном worktree; рабочее дерево и индекс были чисты. Push, deploy, settings/секреты и production не изменялись.

## 1. Union и байтовая идентичность

Независимо пересчитано по `git diff --name-status 864988524 <candidate>`:

- кандидат 1 — **74** пути, кандидат 2 — **6** путей, пересечение — **0**, union — **80**.
- product-коммит — **84** пути: ровно union (80) + 4 version-only файла.
- Для всех 80 путей blob в `47d399e22` совпадает с blob соответствующего кандидата. Единственное ожидаемое расхождение — `plans/docs/param-registry-round1025.meta.md`; обратная замена `2.58.295 → 2.58.294` восстанавливает blob кандидата 1 (`e86c2e10f…`) побайтово.
- Лишние 4 файла: `config/settings.py`, `tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py` — только литерал версии.
- В product-коммите **нет** `plans/reports/*`; docs-only assembly-отчёт остался отдельным коммитом `8a5386a62`.

`32487c1a8` (пин 692) не применялся: кандидат 1 уже содержит финальное состояние 695.

## 2. Registry и пины

- `python tools/gen_param_registry_round1025.py --check` → `CHECK OK: реестр 695 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны.`
- Независимый подсчёт на релизе: `REGISTRY=695`, `GROUPS=123`, `_TAB_BY_GROUP=121`, `TAB_RULES=23`, `categorized=668`, `Settings=478`, secret-строки `49`, дельта `411→695 = 294`.
- `tests/fixtures/round1025/f8_baseline.json` содержит те же `695/123/121/23/294`; `catalog_baseline.json` — 695 ключей.
- `tests/test_round1025_f8_registry.py` — **29 passed**.
- Ослаблений пинов нет: в диффе тестов отсутствуют `pytest.skip`, `xfail`, удалённые тесты/файлы; удалённые assertion-строки — только старые точные `==`-значения (676/692/650/477/48/275/291/668 и т.п.), заменённые точными фактическими. Оракул не ослаблен.

## 3. Миграции

- `services/database.py` blob **`0a90f083e5abb7b539560a068e9393153ed7972c`** идентичен базе.
- Migration-цепочка и файлы с `migration|database|schema` в product-diff отсутствуют.
- Максимальная схема — **v53** (`_SCHEMA_VERSION_SHOP = 53`); v54 отсутствует. Релиз схему не трогает.

## 4. Версия

- 5 файлов / 9 вхождений `2.58.295`:
  - `config/settings.py` — 1
  - `plans/docs/param-registry-round1025.meta.md` — 1
  - `tests/test_q07_field_stats.py` — 3
  - `tools/ui_mod_acl_m4b2_status_e2e.py` — 3
  - `tools/ui_mod_acl_m4b3_status_e2e.py` — 1
- Обратная замена восстанавливает pre-bump blob для каждого из 5 файлов (для meta — blob кандидата 1). Исторические версии в остальных evidence/отчётах не переписывались.
- Runtime: `config.settings.APP_VERSION == "2.58.295"`.

## 5. Shop enablement — проверка кода и фактических путей

Проверено не только тестами:

- `shop.products.image_generation.{enabled,price_xtr,tiers}` читаются/пишутся штатным `GET/POST /api/config`; `enabled` по умолчанию `True`; отсутствующая цена — `MISSING/None`, **не 0**.
  - Собственный HTTP-пробник: 192 item, `image_price = None`, `tiers = None`, `enabled = True`; `POST` цены 10 → 200; после удаления ключа `effective.price_state = missing`, `price = None`.
  - `SHOP_PAYLOAD_SECRET` отсутствует и в списке ключей, и в теле `/api/config`.
- Prompt image_generation серверно авторитетен: `TARGET_REQUIRED_PRODUCTS`, `normalize_image_target`, `MIN_IMAGE_PROMPT_CHARS = 3`; пустой/короткий/нестроковый prompt отклоняется до счёта, текст не обрезается; `build_quote` фиксирует `terms["prompt"]`; `evaluate` даёт `TARGET_UNAVAILABLE` без prompt.
- Membership: `TelegramMembershipPort` вызывает `get_chat_member` для группового `chat_id < 0`; `left`/ошибка API/отсутствие порта → `AccessSnapshot(allowed=False)`, `member/administrator/restricted+is_member` → `True`; глобальный admin и ЛС не ослаблены.
  - Собственный пробник: `left → allowed False reason=membership_not_member`, без порта → `membership_unavailable`, `member → allowed True`.
- `SHOP_PAYLOAD_SECRET` зарегистрирован в `CREDENTIAL_FIELDS`; значение участвует в наборе известных секретов и редактируется `sanitize`.
- Платный checkout без секрета: `closed/secret_missing` **до** создания заказа.
  - Собственный пробник на harness: `orders=0`, `invoices=0`.
- Нулевая цена без секрета остаётся `authorized_unpaid` (существующий контракт), платного списания нет.

Неблокирующее наблюдение: `CREDENTIAL_FIELDS` для `SHOP_PAYLOAD_SECRET` указывает pg-key `keys.shop_payload_secret`, тогда как каталожный ключ — `shop_payload_secret`. Значение всё равно попадает в known-secrets и в `/api/config` не выводится; расходится только метка redaction. На корректность и безопасность релиза не влияет.

## 6. Evidence policy source-first — проверка кода и RED/GREEN

- `_planned_read_capabilities` читает только структурный `plan.capabilities_needed`; `source_code`/`read_source_code` сохраняются как обязательные, общий factual-класс не подменяет их `web_search`.
- `_required_caps_for`: объявленный source идёт первым; `verify/search/recheck` и собственный `web_search/fetch_url` плана только **добавляются** после source.
- `required_caps` использует tool-facing namespace `source_code`; `canonical_capability("source_code"/"read_source_code") == "source_read"`, и `allowed()`/`_evidence_context` читают реальное registry-состояние.
- `DETERMINISTIC_EVIDENCE_CAPS={"source_code"}`; в adaptive-фазе source выполняется детерминированным первым шагом, остальные схемы (включая `inspect_runtime`) остаются в adaptive continuation.
- Честный `required_unmet` путь сохранён: недоступный source даёт `required=True, required_unmet=True, required_caps=()`, typed failure, без web-подмены; derivation даёт `unsupported/tool_absent`.
- Новый файл `tests/test_source_reader_evidence_policy.py` — **14 passed** на релизе; на базе `864988524` тот же файл — **13 failed / 1 passed** (RED подтверждён).
- Spot-check: source+web выполняются source-first; plan-only web сохраняет прежнее поведение; inspect_runtime не выпадает.

## 7. Независимые прогоны тестов

| Набор | Релиз | База `864988524` |
|---|---|---|
| Shop (`test_shop_core/durable/enablement/image_effect/ui_backend/union_grants/web`) | **208 passed** | — |
| Evidence/reader/direct (22 файла, включая 14 `test_direct_*` + 7 source/evol/smart + новый) | **644 passed / 7 failed** | **630 passed / 7 failed**, те же 7 nodeid |
| Action-runtime (6) + `test_tool_router` | **223 passed** | 223 passed (по ранее подтверждённому базовому прогону) |
| Все 62 затронутых test-файла | **1990 passed / 48 failed** | 60 файлов базы: **1900 passed / 112 failed** |
| `test_webapp_js_unit` + `test_menu` | **56 passed / 13 failed** | **56 passed / 13 failed**, те же имена |

Сравнение по полным nodeid: **0 новых падений**, **64 base-only падения исправлены** (ровно пин-волна 676→695). 7 evidence/direct падений совпадают с базой по именам: `test_direct_context_scenarios_asap3::TestStaleSummary::test_lag400_middle_topk_under_pressure`, 5 × `test_direct_fallback_recompose_asap32`, `test_direct_l1_corrective_r1::test_build_l1_context_bot_replies_caps_and_limit`.

Статические/контрактные проверки:

- `python -m tests.routes_contract --check` → **CHECK OK** для `routes_contract.json` и `shop_routes_contract.json`.
- `node tests/js/shop_ui_test.js` → **SHOP-UI-OK**.
- `python -m compileall -q bot.py handlers services web tests` → **rc=0**.
- `git diff --check` наследует только `new blank line at EOF` в `tests/test_shop_enablement.py`; файл побайтово равен blob'у одобренного кандидата, функционального влияния нет.

Ограничение прогона (честно): расширенный набор из 148 webapp/summary/params-файлов был прерван зависанием teardown в **неизменённом** `tests/test_summary_memory.py` (Windows asyncio `close()`); это не файл релиза и не новое падение. Заявленный инвариант «0 новых / 64 исправленных» подтверждён более широким прогоном всех затронутых тестов, а не только узкой выборкой.

## 8. Находки

Блокирующих находок нет.

- **N1 (non-blocking, уже известная):** у membership-вызова нет собственного таймаута; ограничение — `aiogram` 60 s, затем fail-closed. Не деньги и не доступ.
- **N2 (non-blocking):** pg-key метка `keys.shop_payload_secret` в `CREDENTIAL_FIELDS` не совпадает с каталожным `shop_payload_secret`; значение по-прежнему редактируется, `/api/config` его не отдаёт.
- **N3 (environment):** teardown-зависание `test_summary_memory` в широком прогоне; файл не менялся, к релизу не относится.

## 9. Откат

- Код: **`864988524`** (deployed 2.58.294) либо docs-коммит **`c78a7303c`** с идентичным кодом.
- БД: откат не требуется — миграций нет, v53 уже задеплоена, v54 не входит; данные/настройки/секреты не меняются.
- Секреты/настройки: релиз их не меняет; `SHOP_PAYLOAD_SECRET` остаётся отсутствующим, поэтому платный checkout остаётся fail-closed.

## 10. Live-stage checklist (DevOps, затем Orchestrator)

**DevOps — до/во время выката:**

1. Fetch exact `47d399e2257c8e152bd80a901960d116de2223a0` (tree `5642488029f9328a74019ae98faad2b5d94d74c2`), подтвердить ancestry от `864988524`.
2. Проверить effective identity/version после `git pull --ff-only` + `systemctl restart admin_bot`: `APP_VERSION=2.58.295`, deployed SHA = `47d399e22`.
3. Убедиться, что миграция **не выполняется**: `PRAGMA user_version`/schema остаётся **53**, v54 нет; в journal нет migration v54.
4. `python tools/gen_param_registry_round1025.py --check` → 695 == REGISTRY; через admin surface убедиться, что `shop.products.image_generation.{enabled,price_xtr,tiers}` присутствуют.
5. Убедиться, что `SHOP_PAYLOAD_SECRET` по-прежнему отсутствует; `GET /api/shop/catalog` остаётся `checkout.state=partial/secret_missing`; платный checkout fail-closed, счёт/заказ не создаются.
6. Journal scan после рестарта: нет `migration v54`, нет новых ERROR/traceback; health `/healthz` 200; настройки/секреты не изменились.
7. `python manage.py disk audit`, `python manage.py disk cleanup --apply` (deploy-пул keep=2); проверить свободное место и отсутствие своих временных файлов.

**Orchestrator — после успешного выката, в чате «Тестовая»:**

1. Один ход «посмотри свой код»: в журнале `EVIDENCE_POLICY_DECIDED ... required_caps=source_code`, есть `TOOL_CALL_START tool=read_source_code`, ответ опирается на реальный файл/фрагмент; нет `L1_CAPABILITY_REJECTED`; web не подменяет source.
2. `/shop`: у `image_generation` виден prompt-поле (`requires_prompt=true`) и настраиваемая цена; `price_state` — `missing` или `configured`, но не 0; при отсутствии цены/секрета покупка остаётся закрытой. Реальную Stars-покупку не выполнять без отдельного разрешения владельца.
