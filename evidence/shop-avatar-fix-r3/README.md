# SHOP-EXEC-AVATAR-01 — R3 (D1-1/D1-2 closure)

Третья корректива после независимого ревью `evidence/shop-avatar-review-final2/REVIEW.md`
(sha `2a2f3a0f`, вердикт NEEDS_FIXES: D2/D3 PASS, D1 — состояние заказа
исправлено, но остались два пробела). Закрыты оба:

1. **D1-1** — «тихий» пустой возврат транспорта счёта.
2. **D1-2** — утечка слота аватара и невозможность немедленного повтора.

## Идентичность

| | |
|---|---|
| База | `70a34a62db228831c9209329a904a34441e6eb29`, tree `48880cc89af303e7b97871d70cf917c112d42e60` (2.58.346) |
| Предыдущий кандидат (ревью) | `aad20e95efa87bfb650dbddf6a55a7f6e8e81eba`, tree `63ba27df55c18d0bf908bc656fdb244394a368e7` |
| **Кандидат** | `30f4b1f684835a16f02b5f4392a144c4b60a5d53`, tree `5d88dada11f44882a6d1740ae24e60b1af51f292` |
| Worktree | `/scratch/worktrees/b09e23f3a1543f6e/EPIC-LIVING-PERSONALITY-2ef6a0d1792c-659721a2` |

R3-фикс — 6 файлов (`source/r3-fix.diff`, `source/r3-fix-stat.txt`, 449+/4-).
Кумулятивный объём кандидата от базы — 10 файлов (`source/candidate.diff`,
`source/candidate-diff-stat.txt`): R3 не переписывает D2/D3 предыдущего
кандидата, только дополняет его. `source/` содержит фактические файлы
кандидата.

## Что изменено (продукт)

- `services/shop_service.py`
  - `create_invoice`: возврат `create_invoice_link`/`send_invoice`
    проверяется **внутри** cleanup-try через `_invoice_is_deliverable`
    (`None`, пустая/пробельная строка, пустой mapping). Пустой ответ — не
    счёт: `invoice_sent` не пишется, `PaymentStateError("invoice_not_returned")`
    уходит в тот же cleanup. `NoInvoiceRequired` по-прежнему не затрагивается.
  - Новый продуктовый seam `set_checkout_abort` + `abandon_checkout(order_id,
    reason)`: единая граница для web/chat/panel. Она отменяет только
    неподтверждённый `awaiting_payment` (нет платежа, нет `invoice_sent`) и
    вызывает release-хук владельца продукта. Ошибка хука логируется и не
    маскирует исходную причину.
- `services/shop_avatar_effect.py`
  - `AvatarPurchaseService.abandon_checkout`: сессия `previewed/checkout`
    помечается `cancelled` с причиной, source/baseline-файлы удаляются,
    уникальный индекс `idx_shop_avatar_single_open` освобождает слот.
    Платёж, маркер `invoice_sent`, `authorized_unpaid`/`paid`/`executing`/
    `delivered`/`refunded` и активные/терминальные сессии не отменяются.
  - `confirm`: при отказе счёта/бесплатной авторизации вызывается общая
    `self.shop.abandon_checkout(...)`; дополнительный guard не отдаёт
    `kind="invoice"`/«Ожидаю оплату» без реального объекта счёта.
- `web/api/shop.py`
  - Оба failure-пути `/checkout` (платный и free/admin) вызывают тот же
    `abandon_checkout`.
  - Ответ `invoice_created` невозможен без непустой строки-ссылки: пустое
    значение превращается в `offer_unavailable` (текст «Не удалось создать
    счёт…»), а не в ложный успех.
- `bot.py`
  - Production-обвязка: `set_checkout_abort(_avatar_service.abandon_checkout)`
    рядом с preflight/validator.
- `tests/test_shop_avatar_effect.py` (+5 тестов): прямой контракт
  `create_invoice` при `send_invoice -> None`; `confirm` без счёта; free-отказ;
  два negative-контроля (подтверждённый платёж и `invoice_sent` не
  отменяются); в `make_stack` установлен abort-seam.
- `tests/test_shop_web.py` (+2 теста): `create_invoice_link -> None` и
  `""`; free/admin отказ; в обоих — отменённый заказ, `cancelled`-сессия,
  удалённые файлы, немедленный успешный повтор; в `_avatar_web_harness`
  установлен abort-seam.

## Проверки

| Команда | Результат | Лог |
|---|---|---|
| focused: `test_shop_web + avatar_effect + web_prepay_clarify + owner_free + acceptance_virtual_e2e` | **225 passed** (было 218 + 7 новых) | `tests/focused.log` |
| `tests/test_shop_avatar_effect.py` | **51 passed** (46 + 5) | `tests/avatar-46.log` |
| `tests/test_shop_owner_free_privilege_01.py` | **28 passed** | `tests/owner-free-28.log` |
| `tests/test_shop_web.py -k "avatar or payload_keys_accept or unfinished_quote"` | **13 passed** (11 + 2 новых) | `tests/targeted-11.log` |
| 5 JS-гейтов (`shop_ui`, `shop_chat_config_web`, `shop_checkout_offer_summary`, `shop_duration_selection`, `app_methods_dup_keys_guard`) | все OK | `tests/js-tests.log` |
| broad, 12 файлов (список ниже) | **532 passed** | `tests/broad-12f.log` |
| broad2, 18 файлов = broad + settlement r1/r2/r3/r4 + image_effect + personality_task_effects | **699 passed, 3 failed** | `tests/broad2-18f.log` |

Файловый список предыдущей посылки не сохранялся, поэтому broad-наборы
зафиксированы явно:
`core, durable, panel, web, avatar_effect, auction, claims_conflict,
owner_free_privilege_01, moderation_intake, union_grants, ui_backend,
acceptance_virtual_e2e` (+ `settlement_fix_2026_12_12`,
`settlement_fix_r2_2026_12_12`, `settlement_fix_r3_2026_12_13`,
`settlement_fix_r4_2026_12_13`, `image_effect`,
`personality_task_effects`).

### Три падения broad2 — base-identical

`tests/broad2-three-base-70a34a62.log` — тот же exact base
`70a34a62` (`git archive 70a34a62`), та же команда только на 3 тестах:

- `test_shop_settlement_fix_2026_12_12.py::test_two_compatible_shared_purchases_both_hold`
- `test_shop_settlement_fix_r2_2026_12_12.py::test_compatible_shared_behavior_overlays_coexist_and_survive_cancel`
- `test_shop_settlement_fix_r4_2026_12_13.py::test_reverse_free_agreement_zero_price_is_not_rejected`

База: **3 failed**. Кандидат: те же 3 failed, 699 passed. Изменение их не
касается (claims/settlement, ни один из затронутых файлов не менялся).

## D1-1 / D1-2: base RED → candidate GREEN

`scripts/api_probe.py` — один и тот же скрипт для базы и кандидата; реальные
web-приложение, заказы, счета, сессии и файлы аватара, подменены только
Telegram-транспорт/скачивание и profile-порт.

| Кейс | База `70a34a62` | Кандидат |
|---|---|---|
| W1 `create_invoice_link -> None` | `invoice_created`, `invoice_link: null`, заказ `awaiting_payment`, сессия `previewed`, файлы на месте | `offer_unavailable`, заказ `cancelled`/`none`, сессия `cancelled`, файлы удалены |
| W2 ссылка `""` | то же ложное `invoice_created` | `offer_unavailable`, всё очищено |
| W3 немедленный повтор после W1 | `offer_unavailable`, `slot_occupied` | `invoice_created` с реальной непустой ссылкой |
| W4 free/admin отказ после preflight | заказ `awaiting_payment`, сессия `previewed`, файлы на месте, копия печатает `authorize down` | `offer_unavailable`, заказ/сессия `cancelled`, файлы удалены; повтор → `authorized_unpaid` |
| C1 chat `send_invoice -> None` | `kind=invoice`, текст «Ожидаю оплату…», заказ `awaiting_payment`, сессия `checkout`, повтор → `slot_occupied` | `AvatarPurchaseError(invoice_failed)`, заказ/сессия `cancelled`, файлы удалены, немедленный повтор даёт реальный счёт |
| C2 chat free-отказ | заказ `awaiting_payment`, сессия `checkout`, повтор → `slot_occupied` | заказ/сессия `cancelled`, немедленный повтор `free` → `authorized_unpaid` |
| W5/C3 negative-контроль | нет seam (пропущено) | платёж и `invoice_sent` сохраняются, сессия и файлы остаются |

Артефакты: `checks/api-probe.json` (PASS, 9/9 кейсов),
`checks/base-api-probe.json` (FAIL на 7 кейсах — ожидаемые RED).

Примечание: `session_status` возвращён в probe: C1/C2 показывают
`session_status=checkout` на базе и `cancelled` на кандидате; W1 — `previewed`
на базе и `cancelled` на кандидате.

## Rendered-проверки (кандидат)

Изолированный стенд: реальный `web.app.create_app`, реальные
`ShopPaymentService`/`OrderService`/SQLite, реальные avatar
preflight/validator/abort; подменены только Telegram и profile.

- `checks/rendered-probe.json` — Playwright/Chromium, **27/27 PASS**,
  `tests/rendered-probe.log`; скриншоты `screens/member-*.png`,
  `screens/owner-*.png`.
  - member 390/320: нет file picker, CTA «Пришлите фото в чат» disabled,
    нет горизонтального overflow (320: doc/body/inner = 320),
    честная инструкция про фото в чате.
  - owner 1280: без изображения CTA «Изображение не выбрано» disabled;
    реальный admin upload даёт `avat_…`; валидный запуск → «Запущено»,
    в покупках нет «Ожидаю оплату»; форсированная ошибка checkout не даёт
    ложного успеха и не создаёт заказ.
- `checks/browseruse.json` + `screens/browseruse-*.png` — независимый
  Browser Use (отдельная Chrome-сессия, порт 8860, свежий стенд):
  member 390/320 (0 file inputs, disabled CTA, overflow false),
  owner 1280 no-image / реальный upload `avat_fe03…` / валидный
  «Установить аватар» → notice «Административный запуск: Установка аватара
  запущена.» / покупки «Запущено», `authorized_unpaid`, ложного
  «Ожидаю оплату» нет.

Фоновые ошибки стенда (не аватарная поверхность, как и в предыдущей посылке):
`/api/config/keys/status` 500 (`IsolatedCache.get_all`), `/api/direct/context-diagnostics`
403, `/api/chat_lore/chats` 503, `/api/memory/embeddings` 503.

## Остаточные платформенные пробелы (не дефекты симуляции)

- Официальный Telegram WebView/Mini App, safe-area, реальные размеры
  устройства — не проверялись (Chromium).
- Реальные Stars: счёт/списание/возврат не выполнялись.
- Реальная загрузка/скачивание медиа и `setMyProfilePhoto`/restore — не
  выполнялись.
- Production-применение аватара к профилю в web-стенде — симуляция
  (profile-порт подменён).
- Живой чат «Тестовая» не затрагивался.

## Некритичные замечания по копии (не блокируют, не исправлялись)

- `web/api/shop.py:5746` — admin-note «Изображение сохранено. Передайте
  asset_id…» показывает внутренний `asset_id`, хотя UI передаёт его сам.
- В покупках строка дублирует длительность: «1 час · 1 ч.»
  (`web/index.html`, `shopOrderTierName` + `shopOrderTierDurationLabel`).
- Обе правки — в файлах, которые меняет незамёрженный web-UX кандидат
  `b2f13a9c` (`web/api/shop.py`, `web/app.js`, `web/index.html`); трогать их
  в этой посылке означало бы конфликт с ним, поэтому оставлены как есть.

## Воспроизведение

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/EPIC-LIVING-PERSONALITY-2ef6a0d1792c-659721a2
PYTHONDONTWRITEBYTECODE=1 /home/node/.venvs/adminbot/bin/python -m pytest \
  tests/test_shop_web.py tests/test_shop_avatar_effect.py \
  tests/test_shop_web_prepay_clarify_2026_12_04.py \
  tests/test_shop_owner_free_privilege_01.py \
  tests/test_shop_acceptance_virtual_e2e.py -q

# base RED (exact 70a34a62, без git-worktree):
git archive 70a34a62 | tar -x -C /tmp/opencode/base-70a34a62
PYTHONDONTWRITEBYTECODE=1 /home/node/.venvs/adminbot/bin/python \
  evidence/shop-avatar-fix-r3/scripts/api_probe.py \
  --worktree /tmp/opencode/base-70a34a62 \
  --identity 70a34a62db228831c9209329a904a34441e6eb29 \
  --tree 48880cc89af303e7b97871d70cf917c112d42e60 \
  --out /tmp/base-api-probe.json

# rendered stand:
PYTHONDONTWRITEBYTECODE=1 /home/node/.venvs/adminbot/bin/python \
  evidence/shop-avatar-fix-r3/scripts/rendered_server.py \
  --port 8853 --root /tmp/shop-avatar-r3/backend
PYTHONDONTWRITEBYTECODE=1 /home/node/.venvs/adminbot/bin/python \
  evidence/shop-avatar-fix-r3/scripts/rendered_probe.py \
  --base http://127.0.0.1:8853 --root /tmp/shop-avatar-r3/backend \
  --screens /tmp/screens --out /tmp/rendered.json
```
