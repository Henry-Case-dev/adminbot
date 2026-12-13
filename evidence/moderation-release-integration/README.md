# MODERATION-RELEASE-INTEGRATION-01 — интеграционный кандидат (Builder)

**Статус:** инженерная интеграция четырёх одобренных кандидатов выполнена,
проверки прогнаны, evidence собрано. Деплой, живой Telegram/Stars и продуктовая
приёмка НЕ выполнялись и не заявляются. Независимое ревью — следующий шаг.

**Кандидат:** `40467460dac9e6b9814ec5bbf569d2e23ba4591b` /
tree `6943458bb411700f607880dd4660d99dc1597e92`
(worktree `/scratch/worktrees/b09e23f3a1543f6e/EPIC-LIVING-PERSONALITY-2ef6a0d1792c-a0d9c0ec`,
detached HEAD, рабочее дерево чистое).

## 1. Точные идентичности

| Роль | Commit | Tree |
|---|---|---|
| База | `70a34a62db228831c9209329a904a34441e6eb29` | `48880cc89af303e7b97871d70cf917c112d42e60` |
| P3 moderation (d5194f58) | `d5194f588e1b34b39ee38e39e1372a63e2616e25` | `0a44cb33f4b649c4ec369aa62ca837de362ad51b` |
| MP-1 pricing (b255ac19) | `b255ac193a3685b4359ee65a30ea786e47b3a3b2` | `502ce158ebd3caf9c191081786b42c1c911728e4` |
| Calendar (841536a96) | `841536a96cbe09df33dcf2f5c5cceee8e92c2a0e` | `96a347e45f56ac7401cb90af5127227c29f30cbc` |
| Avatar (4933ce45) | `4933ce454cc4b79def568a03c5eba73fca02b4b6` | `369025640d0b0de5da0c89de0645302d9eec4ea0` |
| Merge 1 | `1433a21c13943059d9833c6a518da9599404dfd8` | `0a44cb33f4b649c4ec369aa62ca837de362ad51b` |
| Merge 2 | `431f3408d16f018583f456cde43f2a00f97b3427` | `b5655174da428e501d1295072ea32462766bbd83` |
| Merge 3 | `e89e94a7ee710b06ccfdcaf8e0b2cfe169d3d93f` | `63a31538f3700b0128ce8605f03444408334d1e4` |
| Merge 4 | `d23615a30f29ab9df516dd8f1b81b446ee95c085` | `7fcd62849c20b8ed935a67081e060486cd2585f1` |
| Post-merge fix | `40467460dac9e6b9814ec5bbf569d2e23ba4591b` | `6943458bb411700f607880dd4660d99dc1597e92` |

Полная машиночитаемая идентичность — `identity.txt`, `IDENTITY.json`; журнал
merge-коммитов (parents, author, subject) — `merge-log.txt`.

Не включены: `b2f13a9c` (web UX) и `654fc8bfc` (personality cancel, на ревью).

## 2. Порядок merge и конфликты

```
git merge --no-ff d5194f58   -> 1433a21c1  чистый
git merge --no-ff b255ac19   -> 431f3408d  чистый (ort)
git merge --no-ff 841536a96  -> e89e94a7e  чистый
git merge --no-ff 4933ce45   -> d23615a30  конфликт: services/shop_service.py, 2 участка
```

Обе стороны конфликта сохранены, ничего не отброшено и не взято «целиком»; см.
`conflicts/shop_service-merge4.md`:

* `create_invoice`: календарный гвард `_assert_task_schedule_reachable` стоит
  **до** `try`, поэтому недостижимое расписание не считается неудачным счётом и
  не меняет status/version заказа (calendar F2-M1); внутри `try` сохранена вся
  release-структура avatar (`begin_checkout`, `_invoice_is_deliverable`,
  `sent=bool(send)`, `abandon_checkout(reason="invoice_failed")`).
* `authorize_free`: календарный гвард стоит **внутри** общего `try` avatar после
  admin-проверки, поэтому отклонённая free/admin-попытка освобождается тем же
  `_release_unconfirmed_checkout` (avatar D1-2); платный заказ падает
  `NoInvoiceRequired` до шва и не отменяется.

Остальные файлы merge 4 (в т.ч. `handlers/shop_panel.py`, `services/shop_panel.py`,
`services/shop_moderation_intake.py`, `web/api/shop.py`, тесты) слились
автоматически; их содержимое проверено grep-швами и тестами, а не принято на
веру.

## 3. Доказательства сохранности швов (`checks/seams.txt`, file:line)

| Кандидат | Шов | Место (слитое дерево) |
|---|---|---|
| P3 | формальный источник направлений | `services/shop_moderation_intent.py:409` `CHECKOUT_ACTION_ALIASES`, `:422` `REVERSE_CHECKOUT_ACTIONS`, `:432/:438/:454` функции, `:471/:472` reason/text |
| P3 | отказ в авторитетном intake до записи | `services/shop_moderation_intake.py:3761` `is_reverse_action(current_cap, new_cap)` в `edit_field` (`:3394`) |
| P3 | panel pre-L1 и callback | `handlers/shop_panel.py:3741` (pre-L1 text), `:3650` (callback `_is_reverse_action(opened, capability)`) |
| P3 | единый текст отказа | `services/shop_panel.py:2624` `REVERSE_EDIT_ACTION_TEXT = moderation_intent.REVERSE_ACTION_TEXT` |
| MP-1 | вопрос только о недостающем поле | `services/shop_moderation_intake.py:1905-1906` |
| Avatar | общий шов освобождения | `services/shop_service.py:1741` `_release_unconfirmed_checkout`, `:616` `abandon_checkout`, `:1699` `_cancel_unconfirmed_order` |
| Avatar | вызовы во всех точках входа | `services/shop_service.py:1694` (start_purchase), `:2434` (authorize_free), `:2472` (start_free_user), `:2528` (admin_execute) |
| Avatar | confirm при отказе begin_checkout | `services/shop_avatar_effect.py:1021` begin_checkout, `:1029/:1057/:1066/:1085` abandon_checkout |
| Calendar | гвард до оплаты | `services/shop_service.py:1789` (create_invoice), `:2411` (authorize_free) |
| Calendar | один владелец счёта запусков | `services/shop_task_plan.py:659` `count_scheduled_runs` -> `:671` `schedule_calendar.scheduled_runs`; `services/schedule_calendar.py:687` `scheduled_runs` |
| Calendar F2-M2 | конкретный отказ web | `web/api/shop.py:80` импорт, `:1946` paid-ветка, `:2038` free-ветка |

## 4. Изменение после merge (F2-M1/F2-M2, commit `40467460d`)

Одобренное ревью calendar (`shop-calendar-review-r13-final`) оставило условие
после merge avatar/web: `web/api/shop.py` ловил `TaskScheduleUnreachable`
общим «счёт не создан: товар сейчас недоступен» и освобождал заказ. Теперь web
трактует это как отказ, а не сбой счёта:

* paid: `offer_unavailable` / `schedule_unreachable`, заказ остаётся `QUOTED`
  с той же версией, счёта/`invoice_sent`/ledger-факта нет, текст — канонический
  `services.shop_panel.checkout_error_text` («успевает N из M… Подтвердите
  обновлённое расписание… Звёзды не списаны»);
* free: та же формулировка без Stars, неподтверждённая попытка освобождается
  общим швом.

Тесты: `tests/test_shop_web.py::test_web_paid_checkout_refuses_an_unreachable_schedule_before_any_invoice`
и `..._free_..._without_invoice` (реальный FastAPI app + реальные
`OrderService`/`ShopPaymentService`, подменены только Telegram/queue/grants как
в остальных тестах файла); усилен
`tests/test_shop_task_schedule_base_red_r13.py` (отсутствие счёта,
`invoice_sent`, payment/ledger, неизменные status/version).

Новые пользовательские строки не вводились: используется уже отревьюенный
канонический текст `checkout_error_text`; визуальный объём F2-M2 — существующая
карточка-отказ Telegram, отрендеренная в evidence calendar-кандидата.

## 5. Тестовая матрица и фактические результаты

Все прогоны: `/home/node/.venvs/adminbot/bin/python` 3.12.16,
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD`, `-p no:cacheprovider`, изоляция
tmp/in-memory. Сначала compileall + whitespace:

| Шаг | Команда | Результат | Лог |
|---|---|---|---|
| compile | `compileall -q <47 изменённых .py>` | OK | `logs/compile-and-whitespace.txt` |
| whitespace | `git diff --check` | OK | там же |

Per-candidate регрессии (наборы из README каждого кандидата):

| Кандидат | Набор | Результат | Лог |
|---|---|---|---|
| P3 | `test_moderation_media_allow_filter_01 + test_moderation_reverse_independent_01` | 44 passed | `logs/p3-combined.txt` |
| P3 | focused (target_fallback + media_allow_filter + media_condition + reverse_independent) | **87 passed** (совпадает с evidence) | `logs/p3-focused.txt` |
| P3 | `test_moderation_reverse_edit_bypass_01` | 13 passed | `logs/p3-bypass.txt` |
| P3 | target (target_fallback + natural_target_resolution + target_edit_stage_panel) | 72 passed | `logs/p3-target.txt` |
| P3 | commercial (law13 e2e + parity + acceptance virtual) | **86 passed** (совпадает) | `logs/p3-commercial.txt` |
| MP-1 | `test_shop_moderation_intake.py` | **86 passed** (совпадает) | `logs/pricing-mp1.txt` |
| Calendar | differential_r13 + contract_r12 + base_red_r13 + provenance_r7 + semantic_delay_r8 + preview_term | 61 passed | `logs/calendar-r13.txt` |
| Avatar | focused (web + avatar_effect + prepay + owner_free + acceptance virtual) | **229 passed** (227 + 2 новых) | `logs/avatar-focused.txt` |
| Avatar | panel-probe (P1/P2, реальные handler/service) | PASS, 13/13 и 11/11 | `logs/avatar-panel-free-probe.json` |

Cross-seam и JS:

| Набор | Результат | Лог |
|---|---|---|
| `tests/test_shop_panel.py` | 53 passed | `logs/cross-shop-panel.txt` |
| `tests/test_schedule_calendar.py + task_plan_contract + task_root_fix_r5/r6 + task_delivery_state` | 80 passed, 1 base-identical fail | `logs/cross-calendar-task-plan.txt` |
| `node tests/js/shop_ui_test.js` | SHOP-UI-OK | `logs/js-shop-ui.txt` |

Финальные широкие прогоны:

| Набор | Результат | Лог |
|---|---|---|
| `tests/test_shop_*.py` | **1945 passed, 4 failed** (все base-identical) | `logs/broad-shop.txt` |
| `tests/test_moderation_*.py + test_shop_moderation*.py + test_shop_pending_input_plain_2026_12_12.py` | **566 passed, 1 failed** (base-identical) | `logs/broad-moderation.txt` |

`tests/test_shop_service*.py` в этой линии не существует (проверено glob);
широкий `tests/test_shop_*.py` покрывает все shop-тесты, включая сервисные.
Первый запуск с пустым glob случайно стартовал весь suite и был снят по
таймауту — сохранён как `logs/cross-shop-service.txt`, к продукту не относится.

## 6. Base-identical падения (классификация)

Одноразовый чистый worktree `/scratch/mri-base-70a34a62` на
`70a34a62` / tree `48880cc89af303e7b97871d70cf917c112d42e60` (clean). На нём
воспроизведены те же 5 падений; после классификации worktree удалён.

| # | Тест | Лог базы |
|---|---|---|
| 1 | `tests/test_shop_settlement_fix_2026_12_12.py::test_two_compatible_shared_purchases_both_hold` | `logs/base-red-shop-four.txt` |
| 2 | `tests/test_shop_settlement_fix_r2_2026_12_12.py::test_compatible_shared_behavior_overlays_coexist_and_survive_cancel` | там же |
| 3 | `tests/test_shop_settlement_fix_r4_2026_12_13.py::test_reverse_free_agreement_zero_price_is_not_rejected` | там же |
| 4 | `tests/test_shop_task_plan_contract_2026_12_12.py::test_opposite_chatwide_task_purchase_is_refused` | там же + `logs/base-red-claims-opposite-chatwide.txt` |
| 5 | `tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window` | `logs/base-red-moderation-durable-slice.txt` |

Ни одно падение не выдаётся за зелёное и не относится к merge: идентичные
результаты на базе. Это независимый pre-existing долг.

## 7. Изменённые контракты и риски интеграции

* Web `POST /api/shop/checkout` теперь возвращает `offer_unavailable` /
  `schedule_unreachable` для недостижимого расписания (paid и free) вместо
  общего отказа с отменой заказа. Потребители, различающие `status`, должны
  трактовать это как отказ до оплаты; заказ остаётся `QUOTED` и повторно
  подтверждается.
* Free/admin-путь по-прежнему освобождает неподтверждённую попытку; paid-путь
  не освобождает заказ (сохраняет версию) — это осознанное различие F2-M1/D1-2.
* В слитое дерево вместе с кандидатами вошли их evidence-каталоги
  (`evidence/shop-avatar-fix-r3`, `shop-avatar-exec-fix`,
  `shop-avatar-upload-fix`, `shop-calendar-fix`,
  `virtual-semantic-p3-target-fallback`; 129 файлов, список —
  `diffs/evidence-paths-added-vs-base.txt`). Это закоммиченные evidence
  кандидатов, не runtime; удалять их как «мусор» нельзя. Runtime-изменения —
  только перечисленные выше 30 файлов вне `evidence/`.
* `_assert_task_schedule_reachable` в `authorize_free` вызывается после проверки
  admin-прав: непривилегированный admin_mode-вызов по-прежнему получает
  `AdminRequired` и освобождается.

## 8. Evidence-пакет

* `identity.txt`, `IDENTITY.json` — точные commit/tree/base/worktree.
* `merge-log.txt` — все merge/фикс-коммиты с parents.
* `conflicts/shop_service-merge4.md` — семантика обоих конфликтных участков.
* `checks/seams.txt` — grep-доказательства каждого шва (file:line).
* `diffs/base-70a34a62..integration.product.diff` — интеграция против базы
  (без evidence-каталогов); `diffs/<candidate>..integration.product.diff` —
  что интеграция добавляет/меняет поверх каждого кандидата.
* `logs/*` — все прогоны, включая base-red и probe; без секретов.
* `SHA256SUMS` — контрольные суммы всех файлов пакета (`sha256sum -c`).

## 9. Ограничения и непроверенное (честно)

1. Деплой, production, живой Telegram/Mini App/Stars не выполнялись; это не
   продуктовая приёмка.
2. Новый web-текст F2-M2 проверен тестами на реальном FastAPI-стеке и
   использует уже отревьюенную каноническую строку, но сама web-поверхность в
   этом раунде не рендерилась (Playwright/Browser Use не запускались).
3. Отрендеренный `natural_action_editor` для P3 по-прежнему не исполнялся в
   этом контейнере (нет конфигурации продуктовой модели) — это унаследованный
   gap кандидата, не интеграции.
4. 5 pre-existing падений остаются независимым долгом (§6).
5. Независимое ревью интеграции ещё не проводилось; настоящий документ —
   Builder-evidence, не REVIEW.md.

## 10. Итог по-русски

Четыре одобренных кандидата слиты `--no-ff` в заданном порядке на базу
`70a34a62`; единственный конфликт (`services/shop_service.py`, два участка)
разрешён вручную с сохранением обоих поведений — календарный отказ до оплаты и
освобождение неподтверждённых free/admin-попыток. Каждый несущий шов подтверждён
file:line и зелёными регрессиями кандидатов (P3 87/86, MP-1 86, calendar 61+,
avatar 229 + probe PASS). Широкие прогоны: 1945 passed / 4 failed и 566 passed /
1 failed; все 5 падений воспроизведены на чистой базе и не относятся к merge.
После merge реализовано оставленное ревью calendar условие F2-M1/F2-M2: web
называет конкретную причину «расписание изменилось, звёзды не списаны» и не
теряет quote. Деплой, живой Telegram/Stars и независимое ревью остаются
следующими шагами.
