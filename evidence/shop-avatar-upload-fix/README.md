# SHOP-EXEC-AVATAR-01 — truthful avatar payload and order state

Кандидат: `4273ee38f9f455ffc1930c16c482d22c30977042` (tree
`68914ae8fd2f6b794f479b05d3ba9a73c42ee953`), база
`70a34a62db228831c9209329a904a34441e6eb29`. Продукт проверялся на
изолированном реальном backend (`web.app.create_app` + реальные
shop-роутеры/сервисы/order store); Telegram/Stars — только внешняя граница.
Реальный Telegram, Stars, production и очередь не затрагивались.

## Итог

| Область | До | После | Evidence |
|---|---|---|---|
| Mini App avatar checkout | файл выбирался локально, POST без ссылки на изображение, `offer_unavailable`, оставался `quoted` | файла-обманки нет; явная инструкция прислать фото в чат; CTA недоступен; POST/заказ не создаются | `checks/avatar-web-probe.json`, `screens/member-avatar-checkout-390.png`, `-320` |
| «Мои покупки» / «Активные» | сырой `quoted`, «Активные 1» | `quoted`/`draft` не показываются как покупка и не считаются активными; в detail — «Предложение не завершено» | `tests/test_shop_web.py::test_unfinished_quote_is_hidden_from_purchases_with_human_label`, `tests/js/shop_ui_test.js` |
| Owner без изображения | ложное «Ожидаю оплату» без оплаты | запуск не начинается, CTA «Изображение не выбрано», заказа нет | `checks/avatar-web-probe.json` → `owner_invalid` |
| Валидный payload | admin upload + checkout | реальный `asset_id` уходит в `/api/shop/checkout`, заказ `authorized_unpaid`, UI «Запущено» | `checks/avatar-web-probe.json` → `owner_valid`, `screens/owner-avatar-*` |
| Чат-путь аватара | отправка/ответ фото | не изменён; существующие avatar-тесты зелёные | `raw/pytest-focused.log` (`test_shop_avatar_effect.py`) |

Probe verdict: **PASS**, 21/21 проверок.

## Причина

1. `web/app.js::shopAvatarPicked` сохранял только имя/MIME и локальный
   preview. Загрузки не было: пользовательского upload-seam в сборке нет.
2. `shopTargetPayload` отправлял `description`/`mime_type` без
   `file_id`/`asset_id`/`media_ref`. Серверный
   `avatar_payload_present` требует реальную ссылку.
3. В `web/api/shop.py::_map_web_payload` был fallback, превращавший имя файла
   в `file_id`. Это фабрикация идентификатора, а не загрузка.
4. Ошибка после `freeze_quote`/`begin_checkout` не освобождала заказ:
   оставался `quoted`, а free/admin-путь — `awaiting_payment`.
5. `/api/shop/orders` отдавал `quoted` как обычную строку, а
   `shopActiveOrders` не исключал его. Маппинга статуса не было.
6. Регрессия копирайта: коммит `614de1e2b` заменил честную подсказку
   «изображение из Telegram-чата» на «Выберите изображение — аватар
   изменится», сохранив неработающий file picker.

## Что изменено

**Честный пользовательский путь.** В Mini App нет пользовательской загрузки
файла, поэтому file picker удалён. Вместо него — инструкция: «Пришлите
фотографию в чат или ответьте ею на сообщение с просьбой. Здесь файл выбрать
нельзя. Аватар меняется во всех чатах.» CTA disabled («Пришлите фото в чат»).
Канонический путь остаётся чатовым: отправка фото / ответ фото, существующий
`AvatarPurchaseService.prepare_from_message` и preview.

**Сервер.** Avatar checkout без реальной ссылки отклоняется до draft/quote
(`avatar_image_required`, `target_required`), заказ не создаётся. Убрана
фабрикация `file_id` из имени файла. Ошибка preflight/инвойса освобождает
свежий `quoted`; ошибка free/admin-авторизации освобождает неподтверждённый
`awaiting_payment`. Валидный `asset_id`/`file_id`/`media_ref` проходит.

**Состояние заказа.** `/api/shop/orders` не отдаёт `draft`/`quoted` как
покупку; для detail добавлены человеческие подписи «Не оформлено» /
«Предложение не завершено»; `shopActiveOrders` исключает `quoted`/`draft`.
Оплата, ACL, идемпотентность, возвраты и lifecycle валидных заказов не
менялись.

**Admin test path.** Загрузка в редакторе товара (`/api/shop/admin/avatar/upload`)
остаётся единственным реальным upload-seam; она возвращает настоящий
`asset_id`, который теперь доходит до checkout. В checkout для admin
показывается «Изображение загружено в настройках товара», без технического ID
в пользовательской строке.

## Проверки

```bash
/scratch/venvs/adminbot-sp/bin/python -m pytest \
  tests/test_shop_web.py tests/test_shop_avatar_effect.py \
  tests/test_shop_web_prepay_clarify_2026_12_04.py \
  tests/test_shop_owner_free_privilege_01.py \
  tests/test_shop_acceptance_virtual_e2e.py -q
# 211 passed

for f in tests/js/shop_ui_test.js tests/js/shop_chat_config_web_test.js \
         tests/js/shop_checkout_offer_summary_test.js \
         tests/js/shop_duration_selection_test.js \
         tests/js/app_methods_dup_keys_guard_test.js; do node "$f"; done
# SHOP-UI-OK / SHOP-CHAT-CONFIG-WEB-OK / SHOP-CHECKOUT-OFFER-SUMMARY-OK /
# SHOP-DURATION-SELECTION-OK / METHODS-DUP-KEYS-OK
```

Rendered probe (real backend, system Chromium):

```bash
python evidence/shop-avatar-upload-fix/scripts/avatar_web_probe.py \
  --base http://127.0.0.1:8842 \
  --root /tmp/opencode/shop-avatar-fix/final-backend \
  --avatar evidence/shop-avatar-upload-fix/fixtures/avatar-test.png \
  --screens evidence/shop-avatar-upload-fix/screens \
  --out evidence/shop-avatar-upload-fix/checks/avatar-web-probe.json
# verdict PASS, 21/21
```

Сценарии probe:

- member 390×844: `input[type=file]` = 0, CTA «Пришлите фото в чат» disabled,
  0 POST, 0 заказов, 0 покупок, в «Активных» пусто.
- member 320×720: горизонтального скролла нет, CTA внутри viewport.
- owner без изображения: CTA «Изображение не выбрано» disabled, 0 POST,
  0 заказов, ложного «Ожидаю оплату» нет.
- owner admin: реальный PNG загружен (`avat_...`), checkout содержит
  `asset_id`, заказ `authorized_unpaid`, строка «Запущено».
- независимый API-репродьюсер: POST с одним именем файла →
  `target_required` / `avatar_image_required`, заказов 0.

## Визуальная проверка (unslop-ui / visual-quality)

Затронутая поверхность: модальное оформление «Сменить аватар» в Mini App
(390, 320) и admin-checkout (1280). Вердикт unslop: **Light**.

- Удалён неработающий file picker (ложный орган управления, U4/U7).
- Оставлена короткая инструкция с реальным следующим действием и областью
  («во всех чатах»); тире/двоеточия-склейки не использованы.
- Цена, тариф, срок и глобальность сохранены: это существенные условия.
- `label` без связанного поля заменён на нейтральный заголовок.
- Дублирующего текста и декоративных элементов не добавлено.

## Закрытие findings

- **F2 (avatar confirm)** — закрыт для Mini App: ложный payload больше не
  отправляется, заказ не создаётся; путь через чат сохранён.
- **F3 (остаточный quoted / ложная активность / «Ожидаю оплату»)** — закрыт:
  очистка на ошибках, фильтр `/orders`, исключение из активных, человеческие
  подписи.
- **F1 (star glyph)** — вне области этой задачи, не менялся.
- **F4 (credit grant)** — вне области, не менялся.

## Остаточные пробелы

1. Реальный Telegram-клиент: рендер подсказки, отправка фото, preview и
   применение аватара к профилю бота не проверялись; это свойство чатового
   пути, который не менялся. Существующие `test_shop_avatar_effect.py`
   покрывают preview/confirm/apply на уровне сервиса.
2. В изолированном web-стенде нет `AvatarPurchaseService` preflight, поэтому
   web admin-путь доказывает передачу реального `asset_id` и авторизацию
   заказа, но не применение фото к Telegram-профилю. Это граница стенда,
   отмечена честно.
3. Продуктовое решение «пользовательская загрузка файла в Mini App» не
   принималось: если владелец захочет её, это отдельный media-seam, а не
   исправление текущего контракта.
4. Два несвязанных падающих теста в `tests/test_webapp_hubs_matrix_ui.py`
   (`matrixRoleToggle: async function`, `var MODULES = [`) воспроизводятся на
   базе `70a34a62`; к этому diff отношения не имеют.
5. Контракт payload: `avatar_name` теперь только описание. Внешний клиент,
   который присылал в `avatar_name` настоящий Telegram `file_id`, должен
   передавать его явно в `file_id`/`asset_id`/`media_ref`. В репозитории
   такого клиента нет; прежний fallback фабриковал `file_id` из имени файла и
   именно это исправлено.

## Гигиена

- Изолированный backend на `127.0.0.1:8842` остановлен; временные SQLite,
  artifacts и screenshots вне `evidence/` удалены.
- В evidence сохранены только probe JSON, diff, логи тестов, 7 скриншотов и
  скрипт воспроизведения. Секретов, initData, cookies и production-данных нет.
