# SHOP-EXEC-AVATAR — независимое ревью (r1 + r2)

- Дата r1: 2026-12-04; r2: 2026-12-04
- Reviewer: независимый Reviewer (без правок продукта)

## r1 — исходный кандидат

| Поле | Значение |
|---|---|
| Base | `47d399e2257c8e152bd80a901960d116de2223a0` (2.58.295, v53) |
| Product | `ef5f8f812e1ecd4486a3780849bb5205929521da` |
| Tree | `505cb33b1352d12a4d95deb566b2ce16df388391` |
| Evidence | `73ae86b54bc0019f3abd003c7499aa9c75530698` |

Проверено: реальный путь `set_my_profile_photo`, baseline в managed-каталоге, `effect_produced` checkpoint, сверка `file_unique_id`, один глобальный слот (partial unique), аддитивная миграция на симулированной v53, цена NULL/0/Stars/admin, тексты/скоуп, 39 avatar-тестов. Вердикт r1: **NEEDS_FIXES** по F1 (нет восстановления `applying`/`restoring` после рестарта). F2 — коллизия версии 56 с image-credits и неверный rollback; F3 — generic-путь мог взять оплату без изображения/baseline; F5 — `price_label(None)`; F6 — расхождение evidence по base-red.

## r2 — кандидат после исправлений

| Поле | Значение |
|---|---|
| Branch | `shop-exec-avatar` |
| Base | `47d399e2` |
| Product | `4f692b10b20092ada94fb141baf70536336f2724` |
| Product tree | `b41fb34556201c19545b56ce19cb71423d1e108d` (совпал) |
| Docs | `e54108280` (evidence + r1) |
| Worktree | `...\epic-living-personality-87cdd6f210cf-591eaaad`, clean |
| Delta от r1 | 7 файлов: `bot.py`, `services/database.py`, `services/shop_avatar.py`, `services/shop_avatar_effect.py`, `services/shop_service.py`, `tests/test_shop_avatar_effect.py`, `tests/test_shop_web.py`; несвязанных правок нет |

### 2.1 Что подтверждено
- **F2 исправлен в тексте**: standalone v56 → `user_version = 53`; assembled v57 → `user_version = 56`; порядок v54 → v55 → v56 → v57, блок помечен для перенумерации. Константа пока 56 — это остаётся assembly-действием.
- **F3 реализован**: `ShopPaymentService.checkout_preflight` + `_require_avatar_payload`; `AvatarPurchaseService.preflight_order` создаёт сессию/baseline до `begin_checkout`/invoice; без hook и без payload generic-путь отказывает `TARGET_UNAVAILABLE`; в `bot.py` hook установлен. Тесты `test_generic_avatar_without_image_is_refused_before_payment`, `test_generic_avatar_invalid_image_is_refused_before_payment` проходят; invoice/payment не создаются.
- **F5 исправлен**: `price_label(None)` → «Бесплатно».
- **F6 исправлен в evidence**: воспроизводимый base-red только grants-тест; три action-runtime теста проходят на base и product при запуске из cwd воркtree (подтверждено: base grants+authorization+e2e = 1 failed, 50 passed).
- **Тесты**: `tests/test_shop_avatar_effect.py` — **42 passed**; product 14-file набор — **451 passed / 1 failed** (только grants base-red); base — grants red, три runtime зелёные. `py_compile` изменённых файлов — 0; `git diff --check` — clean.
- **Миграция**: шаги `[50,51,52,53,56]`; DDL аддитивный; слот-индекс теперь исключает `restore_attention`/`restore_conflict`.

### 2.2 Блокирующие остатки F1 (воспроизведены)

**F1a — RESTORE_ATTENTION без applied_id всё равно перезаписывает неизвестный профиль.**
- Ожидалось: «unknown target → restore_attention + slot released, no blind apply»; §8.3 запрещает вслепую перезаписывать внешнее изменение.
- Факт: `_recover_applying` для `applying` без `applied_file_unique_id` и с изменившимся профилем ставит `restore_attention` (первый sweep — корректно, `set_photo` не вызывается). Но следующий sweep берёт `list_attention()` → переводит в `restoring` → `_restore()`; при пустом `applied_id` проверка конфликта (`if applied_id and current_id and current_id != applied_id`) не срабатывает, и baseline **перезаписывает** неизвестный профиль.
- Независимый пробник: `sweep1` → `restore_attention`, профиль `external-new`; `sweep2` → `restored`, профиль `restored-base`, `set_photo` вызван 1 раз. `overwrote_unknown=True`.
- Влияние: нарушение §8.3 и собственного комментария кода; внешняя смена аватара уничтожается. Нужен guard: не восстанавливать при пустом `applied_id` и неизвестном current (оставлять attention/admin), либо ownership/generation-проверка.

**F1b — retry attention→restoring конфликтует с новой APPLIED-сессией и роняет sweep.**
- Ожидалось: `restore_attention`/`restore_conflict` не занимают слот, maintenance продолжает работу.
- Факт: слот освобождён (индекс исключает attention), новая покупка может стать `applied`. Затем старый attention-retry делает `UPDATE ... status='restoring'`; `restoring` входит в unique-индекс, `slot_key='global'` уже занят новой сессией → `sqlite3.IntegrityError: UNIQUE constraint failed: shop_avatar_sessions.slot_key`. В `sweep()` этот `update` ловит только `AvatarSessionConflict/AvatarSessionMissing`, поэтому исключение выходит из `sweep`; `_shop_worker_loop` его ловит и логирует, но фазы in-progress/expired после attention уже не выполняются.
- Независимый SQLite-пробник: `NEW_OPEN_ALLOWED_WITH_ATTENTION=yes`, затем `sweep` → `IntegrityError` из `store.update`.
- Влияние: при наличии attention-сессии и активного оплаченного аватара каждый цикл maintenance падает до восстановления; новый оплаченный аватар никогда не истечёт/не восстановится, crash-recovery не выполняется. Это регрессия, внесённая освобождением слота без безопасного retry.

### 2.3 Прочие замечания
- **F4** остаётся admin-lane: разрешение `restore_conflict`/`restore_attention` не реализовано; теперь слот освобождён, но безопасного admin-разрешения и ownership-проверки нет. Связано с F1a/F1b.
- **F3 integration**: реальный `ShopCatalog` в этой ветке не сохраняет target в `quote.terms` для AVATAR; тесты используют `AvatarTargetCatalog`. Generic panel-путь заработает только после assembly-passthrough (credits `terms["payload"]`) или изменения каталога. Вложенный `media_ref` в shared payload остаётся ограничением коммерческого/assembly-контракта.
- Документация: `plans/reports/shop-exec-avatar-assembly.md` после docs-коммита содержит битую кодировку (mojibake/BOM); на продукт не влияет, но evidence стоит перекодировать.
- `test_shop_web.py::test_attention_status_is_explicit` переведён с avatar на personality, чтобы обойти новый preflight; для проверки статуса это допустимо, отдельного avatar-покрытия attention в web нет.

### 2.4 Ограничения
- Реальная мутация профиля Telegram и реальные Stars/refund не выполнялись; адаптер проверен fake-bot, API подтверждён наличием в aiogram 3.31.0.
- Web/Mini App UI не проверялся.
- Полный base 14-file прогон был прерван рестартами окружения; base-red подтверждён точечным прогоном (grants red, 3 runtime зелёные) и совпадает с r1.
- Миграция проверена на fresh DB и симулированной v53, не на production-копии.

## 3. Итог r2

F2/F3/F5/F6 исправлены и подтверждены. F1 исправлен частично: три новых теста проходят, но (a) unknown-ветка всё равно слепо восстанавливает baseline на следующем sweep и (b) retry attention→restoring падает `IntegrityError` при наличии новой APPLIED-сессии, блокируя expiry/crash-recovery. Оба дефекта воспроизведены независимо и затрагивают §8.3/§23 и оплаченный глобальный аватар.

**Вердикт r2: NEEDS_FIXES.**