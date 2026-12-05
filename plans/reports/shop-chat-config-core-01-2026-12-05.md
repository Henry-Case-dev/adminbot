# SHOP-CHAT-CONFIG-CORE-01 — implementation report

Дата: 2026-12-05
Ветка: `feat/shop-chat-config-core-01`
Base: `f82d4c56d`
Назначение: серверный CORE по одобренному дизайну
`plans/features/shop-chat-config/architecture-2026-12-05.md`.

## 1. Итог

Реализован один scoped-контур коммерческой конфигурации магазина:

- `ShopConfigResolver`/`ShopScope`/scoped `ShopCatalog` — единственная
  production-фабрика каталога;
- явные режимы `inherit/free/fixed/tiers`, включая action-level цены модерации;
- per-chat `chat_profiles.chat_params.overrides`, global `bot_settings`;
- все серверные потребители цены получают catalog по `chat_id`;
- удалены три известных unscoped-обхода (`web/api/shop.py`,
  `shop_avatar_effect._orders_for_avatar`, `bot.py _ShopCatalog()`);
- добавлена атомарная идемпотентная миграция основного чата в существующие
  `bot_settings`/`chat_profiles` с marker, history, NOTIFY и fail-closed
  guard'ами;
- добавлены RED-first контрактные тесты и AST-запрет unscoped-каталога.

Новый каталог, платёжный контур, вторая система голосований или второй
executor не создавались.

## 2. Изменённые файлы

Новые:

- `services/shop_config.py` — `ShopScope`, `PricingMode`, `ConfigSource`,
  `ShopConfigResolver`, typed facades (`vote_policy`, `auction_settings`,
  `notification_settings`, `image_settings`), process resolver setter.
- `services/shop_config_migrations.py` — pure migration plan + одна PG
  транзакция, fingerprint, attribution, preflight, report, marker.
- `tests/support/shop_catalog_factory.py` — явный test scope/catalog.
- `tests/test_shop_chat_config_core.py` — режимы, scope, action price,
  quote snapshot, миграция, blocked/fail-closed.
- `tests/test_shop_chat_config_no_unscoped_catalog.py` — AST/lint F5.

Изменены:

- `services/param_catalog.py` — `pricing_mode`, action-level ключи, per-chat
  auction/votes/notify/image; pricing-unit и `enabled` скрыты из generic UI.
- `services/shop_catalog.py` — mode-aware effective/price/revision,
  `enabled_source`, `pricing_issue`, `action_key`, `commerce_chat_id`,
  `assert_commerce_scope`, scope-aware `setting`, legacy read-adapter только
  до marker.
- `services/shop_service.py`, `services/shop_orders.py` — scoped catalog в
  list/start/invoice/precheckout/payment/execution queue; `freeze_quote`
  принимает scoped catalog; frozen quote/ledger не пересчитываются.
- `services/shop_context.py` — scoped claim/auction price.
- `services/shop_auction.py` — per-chat settings + `moderation_actions`.
- `services/shop_moderation_intake.py` — scoped offer/action price/vote policy.
- `services/shop_votes.py`, `services/shop_vote_notify.py` — scoped vote policy
  и пользовательские notification settings; технические cadence-поля global.
- `services/shop_panel.py`, `handlers/shop_panel.py` — scoped preview и
  duration resolution.
- `services/image_credits.py`, `services/image_generation.py` — chat-scoped
  пакет/free quota/подсказка о покупке.
- `services/shop_avatar_effect.py` — удалён локальный raw-price catalog;
  покупка идёт через scoped service/quote.
- `web/api/shop.py` — scoped storefront/admin, серверная авторизация области
  по header, явные pricing-unit записи, action endpoint, `X-Chat-Id` для
  voting/auction, никакого client price.
- `bot.py` — resolver DI, resolver в payment/claim/notifier, startup migration.
- `tests/test_param_catalog.py`, `tests/test_shop_web.py`,
  `tests/test_shop_enablement.py` — обновлены под новый контракт
  (hidden pricing-unit, explicit reset=free, chat scope header).

## 3. Контракты

### 3.1. Режимы

- `inherit` на chat/action пропускает уровень; на global недопустим.
- `free` — явная цена 0; `fixed` — `price_xtr > 0`; `tiers` — только тарифы,
  базовая цена не прибавляется.
- `NULL`/пустой список/отсутствие ключа не выбирают режим.
- `INVALID` (fixed без цены, fixed=0, пустые/битые tiers, несовместимый
  action-tier) — товар недоступен, не free.
- `DEFAULT_FREE` — только явный код-дефолт для нового товара после marker.
- Legacy `price_xtr`/`tiers` читаются как переходный adapter только до
  `shop.pricing.migration_2026_12_05`.

### 3.2. Модерационные действия

- Приоритет цены: `chat_action` → `global_action` → `chat_product` →
  `global_product` → legacy (до marker) → default free.
- Приоритет `enabled` не зависит от цены: action local/global → product
  local/global → `True`.
- `duration_policy=tiers`: `mute`, `temp_ban`, `delete_new_messages`,
  `media_restrict`; `fixed_only`: `permanent_ban`, `unmute`, `unban`, `kick`,
  `delete_message`, `media_allow`.
- Fixed-only действие никогда не берёт runtime-цену из тарифа; inherited
  tiers даёт `incompatible_inherited_mode`, не «бесплатно».
- До marker legacy product-tier для существовавших `kick`/`delete_message`
  читается как фактическая pre-migration цена (совместимость старого кода);
  миграция фиксирует её явно.

### 3.3. Quote

`Quote.terms` аддитивно содержит:

```json
{
  "commerce_chat_id": -1002661910336,
  "pricing": {
    "mode": "tiers",
    "source": "chat_action",
    "config_revision": "…",
    "price_xtr": 250,
    "enabled": true,
    "tier": {"duration_seconds": 3600, "price_xtr": 250, "label": "Перевести дух"}
  }
}
```

`quote_freshness`/`assert_quote_scope` требуют scoped catalog с
`chat_id == quote.commerce_chat_id`. Оплаченный quote не пересчитывается.

## 4. API для WEB (точная форма)

### 4.1. Storefront

`GET /api/shop/catalog` с `X-Chat-Id`: цены/тарифы/enabled читаются из scoped
catalog. Без header — global defaults. Добавлены поля продукта:
`pricing_mode`, `pricing_source`, `pricing_issue`, `enabled_source`,
`inherits`, `commerce_chat_id` внутри quote.

### 4.2. Admin overview

`GET /api/shop/admin/overview` (`X-Chat-Id` = chat scope, без header = global):

```json
{
  "scope": {"kind": "global|chat", "chat_id": null, "label": "Весь бот",
            "can_edit": true, "source": "bot_settings|chat_params"},
  "products": [{
    "key": "moderation",
    "pricing_mode": "tiers",
    "pricing_source": "chat_product",
    "pricing_issue": null,
    "enabled": true,
    "enabled_source": "chat_product",
    "inherits": false,
    "price_state": "configured",
    "price_xtr": null,
    "tiers": [{"duration_seconds": 3600, "price_xtr": 250, "label": "Перевести дух"}],
    "actions": [{
      "key": "kick", "pricing_mode": "fixed", "pricing_source": "chat_action",
      "pricing_issue": null, "price_state": "configured", "price_xtr": 45,
      "tiers": [], "enabled": true, "enabled_source": "global_product"
    }]
  }],
  "settings": {
    "inheritance": {"catalog_scope": "chat", "local_override": true,
                    "source_label": "Настройки чата"},
    "voting": {"poll_seconds": 600, "quorum": 3, "...": "scoped"},
    "auction": {"enabled": true, "factor_millis": 2000,
                "products": ["personality", "avatar"],
                "moderation_actions": []},
    "image": {"pack_size": 3, "free_daily": 1, "stars_enabled": true}
  }
}
```

`_raw_price_view` в этой же области: `price_state_raw` =
`unset|null|zero|paid|invalid`.

### 4.3. Запись товара

`POST /api/shop/admin/catalog/{product_key}` + `X-Chat-Id` (без header =
global). Старое тело сохранено; добавлены:

```json
{
  "mode": "set|inherit",
  "pricing_mode": "free|fixed|tiers",
  "pricing": {"mode": "tiers", "price_xtr": null,
              "tiers": [{"duration_seconds": 3600, "price_xtr": 250, "label": "…"}]},
  "enabled": true,
  "expected_updated_at": "2026-12-05T…",
  "expected_config_revision": "…"
}
```

- `mode|reset="inherit"` в чате удаляет локальный pricing-unit.
- global reset = явный `free` (0/null/mode=free).
- `fixed` требует `> 0`; `tiers` требует непустой валидный список; иначе 422.
- сервер сам канонизирует `duration_seconds`; client price не принимается.
- ответ: `{ok, scope, product}` с новым scoped effective.
- CAS: `expected_updated_at` → 409 `{code:"conflict", current_updated_at}`;
  `expected_config_revision` → 409 `config_revision_conflict`.

### 4.4. Запись действия модерации

`POST /api/shop/admin/moderation/{action_key}` — то же тело/валидация.
Ответ:

```json
{"ok": true, "scope": {...},
 "action": {"key": "kick", "pricing_mode": "fixed",
            "pricing_source": "chat_action", "pricing_issue": null,
            "price_state": "configured", "price_xtr": 45,
            "tiers": [], "enabled": true}}
```

### 4.5. Voting/auction

`POST /api/shop/admin/settings/voting` и `/settings/auction` принимают
`X-Chat-Id`; без header — только global. Auction body аддитивно принимает
`moderation_actions: []`.

### 4.6. Auth

- `chat_id=None` — только global admin.
- `chat_id` из header проходит серверную проверку роли/матрицы; тело запроса
  область не задаёт.
- Текущий CORE сохраняет существующий `requires_global_admin` для admin
  endpoints и добавляет chat scope для глобального админа. Локальный
  `chat_admins` write-path остаётся ограничением CORE: серверная проверка
  области реализована, но отдельный dependency для локального админа должен
  быть включён в WEB/ACCEPT вместе с UI-селектором.

## 5. Миграция

- Target chat: `-1002661910336` (данные, не вычисление из test chat).
- Значения читаются из фактических `bot_settings`; в коде тарифной сетки нет.
- Одна PG-транзакция: `chat_profiles` FOR UPDATE → merge overrides →
  `bot_settings` global free/0/null → `chat_lore_history` →
  marker/source snapshot → `pg_notify('chat_params_updated')` → commit.
- Global moderation после миграции: `pricing_mode=free`, `price_xtr=0`,
  `tiers=NULL`; старые ключи сохранены в source snapshot.
- Основной чат: точные tiers/цена/enabled; существовавшие `kick` и
  `delete_message` получают explicit snapshot pre-migration effective цены;
  новые fixed-only действия (`permanent_ban`, `unmute`, `unban`,
  `media_allow`) не получают цену и попадают в `requires_configuration`.
- «Тестовая» не получает локальных shop-ключей; наследует global free.
- Fingerprint обязателен: `SHOP_PRICING_MIGRATION_FINGERPRINT`, снятый
  read-only с production непосредственно перед миграцией. Пустой/несовпавший
  → `blocked_source_mismatch`, marker не ставится, ничего не пишется.
- Non-free global вне moderation без attribution →
  `blocked_unattributed_paid`: значение не активируется, resolver даёт
  `config_pending_migration` для затронутого товара во всех чатах без
  локального override. Attribution задаётся данными
  `SHOP_PRICING_MIGRATION_ATTRIBUTIONS` (JSON list/map), после чего повторный
  запуск переносит значение в target и делает global free.
- Preflight: любые чужие локальные shop-ключи →
  `blocked_unexpected_local_override`; любые shop-ключи «Тестовой» →
  `blocked_test_chat_local_shop`.
- Идемпотентность: `applied`/preflight-blocked — no-op; source mismatch —
  повторяемо; `blocked_unattributed_paid` повторяется только при появлении
  explicit attribution.
- Orders/grants/balances/votes/ledger не пересчитываются и не удаляются.
- Rollback: восстановить legacy-ключи из source snapshot, остановить
  продажи, откатить код; `chat_params` не удалять.

Production DB в рамках этой работы не затрагивалась.

## 6. RED/GREEN и метрики

RED-first контракты (до исправлений падали на реальных дефектах):

- effective price игнорировал chat;
- тарифы одного чата влияли на другой;
- invoice/display расходились при локальном override;
- leak основного чата в «Тестовую»;
- unscoped catalog/bypass;
- mode transitions/last tariff/invalid≠free;
- migration preservation/fingerprint/blocked paid.

Итоговые прогоны:

| Набор | Результат |
|---|---|
| Новые CORE/AST тесты | `22 passed` |
| `test_shop_core + durable` | `103 passed` |
| `test_shop_web` | `40 passed` |
| `test_shop_panel + ui_backend` | `77 passed` |
| `test_shop_vote* + moderation*` | `239 passed` |
| `test_param_catalog` | `41 passed` |
| `test_bot_main_flow` | `3 passed` |
| Все `tests/test_shop*.py` | `1179 passed, 31 failed` (r2) |

31 failure — не регрессии CORE: тот же набор падает на base `f82d4c56d`
(`test_shop_personality_task_effects`, `test_shop_task_delivery_state`) из-за
фиксированного `NOW=2026-12-04` в тестах и реального времени 2026-12-05:
grant expiry считается от `NOW`, проверка идёт по текущим часам
(`grant_expired`). Base-прогон подтвердил те же 31 failure.

`py_compile` всех изменённых production/test модулей — OK, `git diff --check`
— OK.

## 7. Честные ограничения

1. **Локальный chat-admin write-path.** Admin endpoints CORE теперь
   используют `roles.access_for` + `chat_admins` + `can_access_chat` +
   `can_edit_param` для chat-scope и остаются global-admin-only для global
   scope. Реальная запись `chat_params.set_chat_params` под local admin в
   unit-окружении не выполняется (fake PG), см. §10.
2. **Миграция требует внешнего fingerprint.** Без
   `SHOP_PRICING_MIGRATION_FINGERPRINT` старт оставляет marker не выставленным,
   а production resolver fail-closed для unmarked paid moderation. Это
   намеренно; DevOps должен снять fingerprint read-only непосредственно перед
   миграцией. Значение не хранится в коде/репозитории.
3. **Legacy test adapter.** `ShopCatalog(settings=MappingSettings(...))` без
   scope сохранён только как тестовый адаптер для старых unit-тестов; AST-тест
   запрещает production-модулям создавать `ShopCatalog`/`_ShopCatalog` вне
   resolver/migration. Production env-флага `allow_unscoped` нет.
4. **Legacy vote rows.** Старые голосования без fixation record продолжают
   читать глобальный fallback `vote_policy()`; новые intake/vote используют
   scoped policy. Исторические решения не пересчитываются.
5. **UI.** `web/app.js`/`web/index.html` не менялись (WEB-01). Форма выше —
   точный серверный контракт, на который должен опираться WEB.
6. **Живой Telegram E2E / production deploy** не выполнялись: CORE не
   деплоится этой задачей, production DB не затрагивалась.

## 8. Корректирующий раунд (review NEEDS_FIXES)

Исправлены блокирующие замечания независимого ревью и credible non-blocking:

- **B1** `chat_lore_history.changed_by` пишется `NULL` (BIGINT-контракт);
  миграционный тест использует строгий PG-фейк, который отвергает строку как
  asyncpg `DataError`.
- **B2** INVALID source больше не превращается в fixed/0 или global free:
  миграция возвращает `blocked_invalid_source` без `chat_patch`/
  `global_updates`, не применяет частично.
- **B3** avatar confirm использует scoped catalog чата покупки
  (`service.catalog_for(session.chat_id)`), а не глобальный scope-enforcing
  catalog; добавлен тест с production-style resolver/scoped catalog.
- **B4** `ShopConfigResolver` читает `ChatParamsCache` с сохранённым `ok`;
  недоступный chat_params даёт `scope_unavailable`/`CONFIG_INCOMPLETE` и
  закрывает платные решения.
- **B5** blocked migration states не проваливаются в `DEFAULT_FREE`: только
  явный chat/action pricing source может обойти блокировку; local inherit и
  price-only остаются `CONFIG_PENDING_MIGRATION`.
- **B6** duration actions (`duration_policy=tiers`) не наследуют
  product/action fixed price; invalid `incompatible_inherited_mode`.
- **B7** shop admin API использует канон `roles.access_for` + `chat_admins`
  + `can_access_chat` + `can_edit_param` для каждого shop-ключа; global scope
  остаётся только global admin. `/admin/overview` отдаёт реальные
  `scope.can_edit`, `can_access_chat`, per-product/action `can_edit`;
  финансовый журнал/replacements скрыты от chat-admin.
- **W1–W4** `_product_payload` и action rows содержат `enabled_mode`,
  `tiers_supported`, `storefront_price_label`, range/count/order-поля,
  `duration_policy`, `inherits`, availability; `_price_label` для tiers —
  реальный диапазон (`250–1000 ★ · 4 тарифа`), voting payload содержит
  scope/chat/can_access/can_edit.
- **N1–N8** scoped price в checkout, `expected_config_revision` у moderation,
  sync snapshot для vote-notifier, единая проверка commerce chat для GLOBAL
  товаров, точные key-исключения в `test_param_catalog`, полный
  source snapshot (`shop.votes.*`), удалён дубль `ban`, advisory lock для
  global shop write/migration.

Фактические SHA и результаты тестов — в финальном сообщении Builder.

## 9. Следующий CORE-инкремент (owner P0 2026-12-05)

Требование владельца о едином динамическом tier-контракте (id/name/duration/
indefinite/price/free/availability/order, dynamic count, add/edit/delete/
disable/reorder, единый availability с vote readiness, reconciliation
duration vs natural-language request, все продукты, без restart/rebuild) —
**самостоятельный следующий инкремент**. Текущий corrective его не
реализует: это требует additive schema/config и изменения всех consumer'ов,
а не только moderation payload. Текущий раунд завершает B1–B7/W1–W4 и
сохраняет существующие настройки/заказы/голоса/балансы.

## 10. Review r2 residuals (corrective follow-up)

Исправлены два блокирующих residual и credible non-blocking:

- **B7 (r2).** `_admin_overview` для chat-scoped admin фильтрует заказы по
  commerce-чату (`origin_chat_id` для GLOBAL-товаров) и не помечает
  GLOBAL-заказ как `viewer_is_admin=True`; суммы не отдаются без права
  (`_order_payload` маскирует `amount_xtr` при `can_view_amount=False`).
  `_admin_actions`/`_vote_actions` принимают `include_global`; локальный
  admin не видит `scope_key='global'` grants/votes. Добавлен probe с
  foreign global order, own global order и global grant.
- **B5 (r2).** Только `blocked_unattributed_paid` может использовать явный
  локальный `chat_product`/`chat_action`. `blocked_test_chat_local_shop` и
  `blocked_unexpected_local_override` — hard block: local free/fixed/
  inherit/price-only остаются `CONFIG_PENDING_MIGRATION`. Тесты
  параметризованы по обоим состояниям и четырём local-вариантам.
- **N3 (r2).** `shop_vote_policy._fixed_legacy_plan` принимает
  `legacy_policy`; intake передаёт scoped `VotePolicy` из `_policy(chat_id)`.
  Global `vote_policy()` остаётся только legacy fallback. Тест запрещает
  global-вызов при переданном scoped policy.
- **B2 consistency.** `blocked_invalid_source` осознанно не входит в
  `MIGRATION_APPLIED_STATES`: миграция не приняла ни одного product-решения,
  runtime сохраняет legacy read-adapter (INVALID остаётся INVALID). Комментарий
  в `shop_config.py` исправлен; тест это фиксирует.
- **Local-admin write evidence.** Overview/auth и достижение канонического
  `_write_scope_items` доказаны тестом с local admin. Реальная запись
  `chat_params.set_chat_params` в fake-PG окружении не выполняется (fake
  профиль отсутствует); production-путь — тот же `set_chat_params`, что у
  global admin, покрыт общими `chat_params` тестами. Это остаётся
  integration-check при живом PG/TMA, не отдельный auth-контур.
- **2.58.313 assembly.** Ветка CORE всё ещё основана на `f82d4c56d`
  (2.58.312). Собирать нужно на `release-2-58-313`, сохранив 2.58.313
  worker-log в `bot.py` и window-retry в `handlers/shop_panel.py`; CORE-хуки
  (`scope_loader`, duration scoping) находятся в отдельных местах. После
  сборки — bump `APP_VERSION` и прогон `test_shop_window_done_retry_05`,
  `test_free_task_cancel_interval`, `test_shop_cancel_intent`,
  `test_shop_window_cleanup_03` вместе с CORE. В этом раунде 2.58.313 не
  мержился в CORE-ветку (release-задача отдельная).

Owner P0 dynamic tier/catalog contract остаётся следующим отдельным
инкрементом (см. §9), в r2 не начинался.

## 11. SHOP-DYNAMIC-CATALOG-CORE-01 (owner P0 2026-12-05) — реализовано

Один динамический scoped-каталог тарифов поверх существующего контура
(`ShopCatalog`/`ShopConfigResolver`/`chat_params`/`bot_settings`); второй
каталог/реестр не создавался.

### 11.1 Канонический тариф

`services/shop_catalog.py` `PriceTier` аддитивно расширен:
`tier_id` (стабильный серверный id), `name` (`label` — совместимый алиас),
`description`, `order`, `indefinite` (`duration_seconds=None`, без дальней
даты), `free` (`price_xtr==0`), `available`, `enabled`; `duration_seconds`/
`price_xtr` — где применимы. `inherit` в effective-view помечает строку,
пришедшую из нижней области (в локальной записи не смешивается с ценой).
`canonicalize_tiers()` — единственный парсер storage→canonical; повторяющийся
срок разрешён (уникальность по `tier_id`), недостающий id выводится
детерминированно (`_stable_tier_id`), переименование/порядок/цена id не
меняют. Порядок: явный `order`, иначе прежняя сортировка по сроку (апгрейд
кода не меняет витрину). Пустой/битый список — INVALID, не «бесплатно».

### 11.2 Миграция legacy-строк

`shop_config_migrations` переносит фактические tiers уже канонически:
детерминированные `tier_id`, `order`, `name` из `label` (без owner-пресетов),
цена/срок/название сохраняются байт-в-байт; повторный прогон даёт те же id
(идемпотентность). `config_pending_migration`/fail-closed для ambiguous
inherit/paid-global сохранены как в §5. `catalog_version` — единый CAS-токен
scoped-снимка (hash effective-формы всех товаров/тарифов/action-уровня).

### 11.3 Админ-CRUD

`POST /api/shop/admin/catalog/{key}` и `/admin/moderation/{action}` принимают
канонические tiers с `tier_id`; `_validate_tiers` использует общий
`canonicalize_tiers`, сохраняет id, принимает `indefinite` и повторяющийся
срок, отвергает дубли id (422). Add/edit/delete/disable/reorder выражаются
составом/`order`/`enabled` списка; кода, привязанного к имени/цене тарифа,
нет. Disabled-тариф не покупается и даёт типизированную причину
`tier_disabled`.

### 11.4 Checkout CAS и заморозка

`CheckoutRequest` аддитивно принимает `tier_id`, `catalog_version`,
`expected_config_revision`, `expected_updated_at`. `_assert_checkout_cas`
проверяет их против одного authoritative scoped-снимка ДО создания
draft/quote; расхождение → 409 (`catalog_version_conflict`,
`config_revision_conflict`, `config_conflict`, `tier_not_found`,
`tier_disabled`) без заказа/списания. Тот же снимок передаётся в
`freeze_quote`; в `quote.terms` замораживаются `tier_id`, `indefinite`,
полный `pricing.tier` (id/name/duration/indefinite/price/free/…).
`quote_freshness` сверяет замороженный tier по id (и `tier_disabled`), а не
только по сроку. `start_purchase`/`freeze_quote`/`evaluate` принимают
`tier_id` аддитивно.

### 11.5 Доступность и голосование

`ShopContextProvider.vote_ready()` и `ShopPaymentService.vote_ready()`
отдают реальную готовность (`BotVotePort`: права `can_send_polls`). Web
product/action availability содержит `vote_ready` и `voting.{required,
available,reasons}` с кодом `VOTE_UNAVAILABLE`; product-level и action-level
строятся из одного значения. Telegram-панель использует типизированные
`Offer.reasons`, а текст недоступности голосования выводится из того же
mapping кода причины (не отдельный статический флаг).

### 11.6 Все потребители

`/api/shop/catalog` и `/api/shop/admin/overview` отдают `catalog_version` и
полные tier-поля (`tier_id/name/order/indefinite/duration/price/free/
available/enabled/inherit`). Telegram-панель рендерит
`имя · срок|бессрочно — цена|Бесплатно|Наследует`, показывает
disabled-тариф с причиной, а indefinite-кнопка несёт стабильный `tier_id`
(конечный уникальный срок сохраняет прежний callback-формат). Web UI не
переписывался (payload аддитивен).

### 11.7 Тесты (RED/GREEN и прогоны)

Новые контрактные тесты:
`tests/test_shop_chat_config_core.py` (+6: ids/order/name/indefinite,
стабильный id при rename/reorder/price, repeated duration/disable,
`catalog_version`, идемпотентная миграция, отказ ambiguous rows),
`tests/test_shop_web.py` (+6: canonical tiers + vote readiness, vote ready,
stale/forged/replayed CAS без списания, `expected_updated_at`/revision,
admin add/edit/disable/delete/reorder, duplicate id), `tests/test_shop_panel.py`
(+3: name+duration+indefinite+free, disabled reason, indefinite callback id).
До правок эти сценарии воспроизводимо падали (детерминированные id
отсутствовали, `catalog_version`/CAS не было, панель печатала только
duration, vote readiness не в payload).

| Набор | Результат |
|---|---|
| `test_shop_chat_config_core` + `_no_unscoped_catalog` | `41 passed` |
| `test_shop_web` | `49 passed` |
| `test_shop_panel` + `dynamic_panel` + `ui_backend` + `panel_lifecycle_58` + `natural_purchase` | `169 passed` |
| `test_shop_core` + `test_shop_durable` | `103 passed` |
| `test_shop_duration_limits` + `test_shop_enablement` + `test_param_catalog` | в общем focused-прогоне |
| все `tests/test_shop*.py` | **31 failed, 1195 passed** |

31 failure — тот же известный fixed-`NOW` набор (23
`test_shop_personality_task_effects` + 8 `test_shop_task_delivery_state`),
идентичный base `ad56cda2` (r4: 31 failed, 1180 passed); сравнение имён
FAILED не дало ни одного отличия. +15 passed = новые тесты. `py_compile`
изменённых модулей и `git diff --check` — OK.

### 11.8 Остаточные интеграционные шаги (честно)

- **2.58.313 assembly.** Ветка по-прежнему основана на `ad56cda2`
  (pre-2.58.313). При сборке сохранить 2.58.313 worker-log и window-retry;
  поднять `APP_VERSION` > 2.58.313 и прогнать CORE + 2.58.313 shop-тесты.
- **Живая приёмка.** Playwright/Browser Use по веб-админке и Telegram E2E —
  после деплоя; в этой задаче не выполнялись (deploy не поручен).
- **Исполнение бессрочного тарифа.** Ни один посаженный исполнитель не умеет
  хранить истинно бессрочный срок (personality/task создают ограниченную
  managed-директиву; moderation требует положительный `duration_seconds`;
  avatar пишет положительный `expires_at`; image/vote не сроковые). Поэтому
  `indefinite`-тариф остаётся валидной конфигурацией (стабильный id, имя, цена,
  `duration_seconds=None` в модели/витрине), но помечается
  `indefinite_unsupported` и не продаётся: панель не строит кнопку, checkout
  fail-closed. В `ProductSpec.supports_indefinite` заложена точка расширения:
  исполнитель с реальным бессрочным сроком включает продажу без правки модели.
- **Повторяющийся срок в Telegram-панели.** Callback `sp:nd:` теперь всегда
  несёт стабильный `tier_id` (когда он известен), а `_handle_duration`
  фиксирует выбранный id для любого тарифа; preview/quote/checkout разрешают
  тариф по id, а не по первому совпадению длительности.

## 12. Корректива r1 (SDC-01…SDC-07)

Основание: независимое ревью
`review-shop-dynamic-catalog-core-01-r1-2026-12-05.md` (7cebc662, NEEDS FIXES).
База корректировки — кандидат `82d354b1`; принятый r9 web-клиент `b79d2da7`
не переписывался (`web/app.js` не изменён).

### 12.1 Что исправлено

- **SDC-01 — глобальный inherit.** `ShopCatalog.effective` ставит `inherit=True`
  только для chat-scope, чьи значения пришли из глобальной области. В области
  «Весь бот» собственные тарифы конкретны: реальные name/duration/price видны,
  глобальное сохранение не падает.
- **SDC-02 — контракт id.** `PriceTier.as_payload` выдаёт и `tier_id`, и
  документированный алиас `id` с одним значением. `canonicalize_tiers`
  принимает `id` наравне с `tier_id` (конфликт двух разных id — INVALID).
  `/api/shop/catalog`, `/api/shop/admin/overview`, action-строки, legacy
  `/admin` и ответ checkout несут оба поля. r9-shaped сохранение
  (id/name/label/description/indefinite/inherit/price/free/enabled/order)
  проходит, сохранённые id после reload идентичны. Чисто унаследованный список
  (`inherit=true`, `price=null`) в chat-scope трактуется как «оставить
  наследование» (удаление локального unit), смешанный список и глобальный
  inherit — 422 fail-closed.
- **SDC-03 — натуральная покупка indefinite.** `_duration_from_catalog` больше
  не делает `int(None)`; неоднозначная/бессрочная длительность ведёт в реальный
  chooser. Бессрочный тариф без executor-возможности не продаётся с точной
  причиной `indefinite_unsupported`; никакой подмены 366d/дальней датой.
- **SDC-04 — repeated duration.** `duration_choice_view` кладёт `tier_id` в
  `sp:nd:`; `_handle_duration` фиксирует его для любого выбранного тарифа;
  preview/quote идут по `tier_id`. Одинаковый срок с разной ценой больше не
  подменяется первым тарифом.
- **SDC-05 — paid/free по выбранному тарифу.** `_configured_price_is_paid`
  принимает `tier_id`, берёт цену из authoritative snapshot и учитывает
  `tier_supported`; бесплатный indefinite/repeated тариф не закрывается как
  платный. Product- и action-level availability используют один
  `_tier_payloads`/`_product_availability`.
- **SDC-06 — CAS-токены клиенту.** Payload каталога, admin overview (product,
  action, scope) и ответы сохранения отдают `revision`/`config_revision` и
  `updated_at` рядом с `catalog_version`. r9 отправляет ровно эти значения;
  stale/forged по-прежнему 409 (`config_conflict`,
  `config_revision_conflict`, `catalog_version_conflict`), легитимный поток
  проходит.
- **SDC-07 — семантика indefinite.** Явно ограничена capability-флагом
  `ProductSpec.supports_indefinite` (сейчас `False` для всех посаженных
  исполнителей); тест доказывает, что при `True` тот же тариф продаётся
  (гейт — возможность исполнителя, не хардкод). Silently в permanent/366d не
  превращается.

### 12.2 RED на базе `82d354b1`

Те же новые/обновлённые тесты, скопированные в отдельный worktree на
`82d354b1`, падают 10/10:

```text
test_global_scope_tiers_are_concrete...        assert [True,True,True] == [False,False,False]
test_canonical_tiers_accept_r9_id_alias...     assert 'tb037266c358e' == 'keep-me'
test_indefinite_purchase_gate...               TypeError: ProductSpec(... supports_indefinite)
test_dynamic_tiers_have_stable_ids...          assert 100 is None
test_natural_repeated_duration...             assert {None} == {'dup-a','dup-b'}
test_natural_indefinite_tier...                TypeError: int(None) handlers/shop_panel.py:1087
test_catalog_payload_exposes_r9_cas_tokens...  KeyError: 'revision'
test_r9_shaped_tier_payload_round_trips...     ids regenerated, not r9-a/r9-b
test_inherit_tier_rows...                      HTTPException 422
test_configured_price_is_paid...               TypeError: takes 3 args (tier_id missing)
```

### 12.3 GREEN на коррективе

| Набор | Результат |
|---|---|
| `tests/test_shop_chat_config_core.py` | **44 passed** (было 41) |
| `tests/test_shop_panel.py` | **50 passed** (было 49) |
| `tests/test_shop_natural_purchase.py` | **65 passed** (+2 новых) |
| `tests/test_shop_web.py` | **53 passed** (было 49) |
| `tests/test_shop_release_258298.py` | **7 passed** |
| `test_shop_core`+`durable` | **103 passed** |
| `duration_limits`+`enablement`+`param_catalog` | **171 passed** |
| все `tests/test_shop*.py` | **31 failed, 1205 passed** |
| FAILED по модулям | 23 `test_shop_personality_task_effects` + 8 `test_shop_task_delivery_state` — идентично base `ad56cda2` |

`+25 passed` к базе (1180 → 1205). `py_compile` изменённых модулей/тестов и
`git diff --check` — OK. Web UI не менялся; проверка r9 — через точные
read/write-shapes из `b79d2da7` (`raw.id`, `payload.tier_id = serverId`,
`expected_config_revision`/`expected_updated_at`, inherit-строки).

### 12.4 Остаточные live/assembly шаги

Не изменились относительно §11.8: сборка на `release-2-58-313`, bump
`APP_VERSION`, Playwright + Browser Use, Telegram live E2E, реальная
PostgreSQL-миграция и production deploy — отдельным поручением. Эта
корректировка не выполняла deploy и не трогала production DB.
