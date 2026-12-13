# SHOP-EXEC-AVATAR-01 — corrective candidate (D1/D2/D3)

Исправление блокирующих дефектов, найденных независимым исполнителем в
кандидате `4273ee38`: ложный `awaiting_payment` после отказа транспорта
счёта (D1), доверие произвольному `file_id` на web-границе (D2) и
человеческие формулировки/маршрутизация реальной `AvatarPurchaseError` (D3).

## Идентичность

| | |
|---|---|
| База | `70a34a62db228831c9209329a904a34441e6eb29`, tree `48880cc89af303e7b97871d70cf917c112d42e60` (2.58.346) |
| Кандидат | `aad20e95efa87bfb650dbddf6a55a7f6e8e81eba`, tree `63ba27df55c18d0bf908bc656fdb244394a368e7` |
| Worktree | `/scratch/worktrees/b09e23f3a1543f6e/EPIC-LIVING-PERSONALITY-2ef6a0d1792c-659721a2` |
| Предыдущий кандидат | `4273ee38f9f455ffc1930c16c482d22c30977042`, tree `68914ae8fd2f6b794f479b05d3ba9a73c42ee953` |

## Что изменено (продукт)

- `services/shop_service.py`
  - `ShopPaymentService._checkout_target_validator` + `set/has/validate_checkout_target`:
    продуктовая граница резолвит цель **до** draft/quote.
  - `create_invoice` обёрнут в cleanup: любой отказ до фактического счёта
    (включая `create_invoice_link`/`send_invoice`) отменяет неподтверждённый
    `awaiting_payment`; подтверждённый платёж или маркер `invoice_sent`
    никогда не отменяются. `NoInvoiceRequired` не затрагивается.
- `services/shop_avatar_effect.py`
  - `AvatarPurchaseService.validate_target`: то же серверное разрешение
    `file_id` (bot download) / `asset_id` / `media_ref` (asset store), что и
    `preflight_order`, но без создания сессии/baseline.
- `bot.py`
  - В production-обвязке установлен `set_checkout_target_validator(...)`.
- `web/api/shop.py`
  - Для avatar web-checkout обязательны preflight + target validator; без
    них заказ не создаётся (`avatar_unavailable`).
  - Произвольный `file_id`/`asset_id`/`media_ref`, а также `description`/
    `avatar_name` (`+mime`) отклоняются **до** draft/quote/invoice.
  - Ошибка реальной `AvatarPurchaseError` (`source_missing`/`source_invalid`)
    ведёт к инструкции «Отправьте фотографию», а не к generic-тексту.
  - Убрана двойная точка; текст отказа транспорта больше не выдаёт
    «товар сейчас недоступен» и не печатает английскую причину
    (`authorize down`).

## Тесты

Новые/расширенные проверки:

- `tests/test_shop_web.py`
  - `test_avatar_web_arbitrary_media_refused_before_order` — arbitrary
    `file_id`/`asset_id`/`media_ref`/`description`/`avatar_name(+mime)`:
    0 заказов, 0 счетов.
  - `test_avatar_web_without_preflight_refuses_before_invoice` — без
    preflight/validator счёт не создаётся.
  - `test_avatar_web_resolved_chat_media_creates_invoice` — валидный
    `file_id`, реально скачанный сервером.
  - `test_avatar_web_resolved_asset_creates_invoice` — валидный
    серверный asset.
  - `test_avatar_web_admin_uploaded_asset_allows_checkout` — реальный
    admin upload → asset → admin free run, без счёта.
  - `test_avatar_invoice_transport_failure_leaves_no_false_awaiting_payment`
    — падение `create_invoice_link` после `begin_checkout`: заказ
    `cancelled`, нет «Ожидаю оплату», нет счёта, копия без `..`.
  - `test_avatar_invoice_preflight_failure_leaves_no_quoted_order` —
    реальная `AvatarPurchaseError`, маршрут к «фотографию».
  - `test_avatar_free_run_failure_never_leaves_false_awaiting_payment` —
    human-текст без `authorize down`, заказ отменён.
- `tests/test_shop_avatar_effect.py`
  - `test_confirm_invoice_transport_failure_cancels_checkout` — чатовый
    `AvatarPurchaseService.confirm`: `invoice_failed` + `cancelled`,
    `financial_state=none`.
- `tests/test_shop_acceptance_virtual_e2e.py`
  - web-checkout avatar использует реальный серверный asset и реальные
    preflight/validator (production-подобная обвязка).

### Результаты (candidate `aad20e95`)

| Команда | Результат | Лог |
|---|---|---|
| `pytest tests/test_shop_web.py tests/test_shop_avatar_effect.py tests/test_shop_web_prepay_clarify_2026_12_04.py tests/test_shop_owner_free_privilege_01.py tests/test_shop_acceptance_virtual_e2e.py -q` | **218 passed** | `tests/focused-pytest.log` |
| `pytest tests/test_shop_avatar_effect.py -q` | **46 passed** | в focused |
| `pytest tests/test_shop_owner_free_privilege_01.py -q` | **28 passed** | в focused |
| `pytest tests/test_shop_web.py -k "avatar or payload_keys_accept or unfinished_quote" -q` | **11 passed** | в focused |
| 5 JS-гейтов (`shop_ui`, `shop_chat_config_web`, `shop_checkout_offer_summary`, `shop_duration_selection`, `app_methods_dup_keys_guard`) | все **OK** | `tests/js-tests.log` |
| широкий shop-набор (12 файлов) | **432 passed** | `tests/broad-pytest.log` |
| широкий shop-набор (18 файлов) | **393 passed, 3 failed** (3 падения воспроизводятся на базе `70a34a62`: claims/settlement, не связаны с изменением) | `tests/broad2-pytest.log` |

### Base RED / candidate GREEN

- `checks/base-api-probe.json` — база `70a34a62`:
  - `arbitrary file_id` → `invoice_created`, заказ `awaiting_payment`;
  - падение транспорта счёта → `awaiting_payment`, копия
    «товар сейчас недоступен..».
- `checks/api-probe.json` — кандидат: D1/D2/D3 PASS (11 API-кейсов +
  чатовый `confirm`).

## Rendered-проверки

Изолированный стенд: реальный `web.app.create_app`, реальные
`ShopPaymentService`/`OrderService`/SQLite, реальные avatar
preflight/validator; подменены только Telegram/profile (внешняя граница).

- `checks/rendered-probe.json` — Playwright (Chromium), **27/27 PASS**:
  member 390/320, owner 1280 (no-image, admin upload, valid checkout,
  purchases, error), API-негативы.
- `checks/browseruse.json` + `screens/browseruse-*.png` — независимый
  Browser Use (отдельный Chrome): member 390/320 — нет file picker,
  CTA «Пришлите фото в чат» disabled, нет overflow при 320; owner 1280 —
  «Изображение не выбрано» disabled, реальный admin upload, CTA
  «Установить аватар», запуск→«Запущено», без «Ожидаю оплату».
- Скриншоты Playwright: `screens/member-*.png`, `screens/owner-*.png`.

Замечание по стенду: фоновые запросы `/api/config/keys/status` (403/500 из-за
`IsolatedCache.get_all`) и `/api/direct/context-diagnostics` (403) — артефакты
изолированного стенда, не аватарная поверхность; они не влияют на проверенные
состояния. На 320 px всплывающий toast этого фонового 403 был снят после
ожидания, чтобы скриншот показывал именно checkout.

## Остаточные платформенные пробелы

- Официальный Telegram WebView/Mini App, safe-area и реальные размеры
  устройства не проверялись (стенд — Chromium).
- Реальные Stars: создание/оплата/возврат не выполнялись.
- Реальная загрузка/скачивание медиа и `setMyProfilePhoto`/restore не
  выполнялись.
- Production-применение аватара к профилю (AvatarPurchaseService preflight +
  profile apply в web-стенде) остаётся симуляцией.
- Живой тестовый чат «Тестовая» не затрагивался.

## Воспроизведение

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/EPIC-LIVING-PERSONALITY-2ef6a0d1792c-659721a2
PYTHONDONTWRITEBYTECODE=1 /home/node/.venvs/adminbot/bin/python -m pytest \
  tests/test_shop_web.py tests/test_shop_avatar_effect.py \
  tests/test_shop_web_prepay_clarify_2026_12_04.py \
  tests/test_shop_owner_free_privilege_01.py \
  tests/test_shop_acceptance_virtual_e2e.py -q
for t in shop_ui_test shop_chat_config_web_test shop_checkout_offer_summary_test \
         shop_duration_selection_test app_methods_dup_keys_guard_test; do
  node tests/js/$t.js
done
PYTHONDONTWRITEBYTECODE=1 /home/node/.venvs/adminbot/bin/python \
  evidence/shop-avatar-exec-fix/scripts/api_probe.py \
  --out /tmp/api-probe.json
```

Rendered stand и probe: см. `tests/rendered-probe.log` и команды в
`scripts/rendered_server.py` / `scripts/rendered_probe.py`.
