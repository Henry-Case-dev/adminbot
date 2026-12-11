# SHOP-ACCEPTANCE-01 — виртуальная приёмка всех товаров магазина

Задача: `SHOP-ACCEPTANCE-01`, P0. Проверенный кандидат: `5f4dc044c`
(код/тесты) + `98c84cc92` (evidence); базовый интегрированный `f6f508b78`.
Worktree: `/home/node/.local/share/opencode/worktree/76e8b5/shop-accept-fix`.

Этот прогон — итерация после независимого review (findings F1–F6). В отличие от
предыдущей версии отчёта, продуктовый код изменён: lease identity в
`services/shop_execution.py` и повторная инициализация `DatabaseService`
(устранение реальных утечек). Тесты не ослаблялись; добавлены регрессы.

## Candidate binding (F1)

Все результаты ниже сняты на чистом дереве тестируемого кандидата.

```
timestamp_utc : 2026-12-11T13:31:39Z
git rev-parse HEAD : eadb8bdcb91e42184b17a387e695fdaa78d63e19
git tree      : 633969fe487743b58e0ad67eea0fbe495b033336
git status --porcelain : <empty>   (clean)
python        : Python 3.12.16
pytest        : pytest 9.2.0
```

sha256 тестовых/затронутых файлов кандидата (`git show eadb8bdcb:<path>`):

```
2856fa105b4762b6d4614c084729a616cd06b999f121e9d49e6b7a3d95f6a397  services/shop_execution.py
ce1bf4728521c4c44b5a64bb815a407225125cbe9cebe8cb45086010cc228fa9  services/database.py
31111734a35b95f2d470175695009dc55fc027caf0d5f43d4d6c66da15b0e2a7  tests/support/vote_simulation.py
48f1f8ebc611e691518e9f0da26b5ea1128c613fd13336470a827ae6dc9daac4  tests/test_shop_acceptance_virtual_e2e.py
9bce3642b5c7de83ac02d511dfb2ffaa206473f71fc2928dcf666434693829ed  tests/test_shop_personality_task_effects.py
c4143d2838862693cb43be0ee4d5355968a884ea8ac31828ac4679edbc7bccab  tests/test_shop_ui_backend.py
```

Полный вывод `rev-parse/status/sha256/versions` сохранён в
`candidate-binding.txt`. Коммит с evidence идёт поверх этого дерева и добавляет
**только** файлы каталога `evidence/`; проверка эквивалентности продукта/тестов
между протестированным `eadb8bdcb` и итоговым HEAD приведена в конце документа.

## Что именно проверено и чем

Основной новый набор: `tests/test_shop_acceptance_virtual_e2e.py` — **56 тестов**.
Реальные `aiogram.Dispatcher`, `Message`/`CallbackQuery`/`Update`, `Bot` за
`FakeTelegramSession`, реальные `handlers.shop_panel`, `ShopPaymentService`,
`OrderService`, `SQLiteShopStore`, `ShopVoteStore`, `ShopVoteLifecycle`,
`action_grants`, `ShopOrderExecuteWorker`, `image_credits` и эффекты товаров.
Виртуальны только Telegram Bot API (включая Stars-инвойсы и эффекты), внешний
генератор изображений и профиль аватара; настоящие Stars/Telegram Test Server
не использовались.

Сводный прогон (16 ключевых файлов, включая новые тесты и глубокие эффекты),
теперь с именами тестов (`-v`):

```
/scratch/temp/recovery-evidence/venv-adminbot/bin/python -m pytest \
  tests/test_shop_acceptance_virtual_e2e.py \
  tests/test_commercial_path_law13_e2e.py \
  tests/test_vote_simulation_acceptance.py \
  tests/test_shop_panel.py \
  tests/test_shop_personality_task_effects.py \
  tests/test_shop_avatar_effect.py \
  tests/test_shop_image_credits.py \
  tests/test_shop_core.py \
  tests/test_shop_durable.py \
  tests/test_shop_owner_free_privilege_01.py \
  tests/test_shop_natural_purchase.py \
  tests/test_shop_agentic_execution.py \
  tests/test_shop_moderation_intent.py \
  tests/test_shop_moderation_intake.py \
  tests/test_shop_web.py \
  tests/test_shop_ui_backend.py -v
```

Результат: **736 passed**, exit 0, без `leaked aiosqlite`. Сырой лог с именами
тестов: `pytest-acceptance-raw.txt`.

Командованные отдельные прогоны:

```
pytest tests/test_shop_acceptance_virtual_e2e.py -v  -> 56 passed
pytest tests/test_shop_ui_backend.py                -> 33 passed
```

Их сырые логи: `pytest-acceptance-file-raw.txt`, `pytest-ui-backend-raw.txt`.
Список node id acceptance-набора: `pytest-acceptance-nodeids.txt`.

Весь набор `tests/test_shop_*.py` (**1616 тестов**; JS-меню отдельно):

```
python -m pytest tests/test_shop_*.py -q \
  --ignore=tests/test_shop_menu_behavior_js.py
-> 1616 passed, exit 0, без leaked aiosqlite
```

Сырой лог: `pytest-all-shop-raw.txt`. JS-меню отдельно:
`pytest-shop-menu-js-raw.txt` — **2 passed**.

## Матрица виртуальной приёмки

| № | Свойство | Новый тест | Итог |
| --- | --- | --- | --- |
| 1 | `/shop` и `/shop@adminbot` через настоящий Dispatcher: одна панель, повторное открытие редактирует то же окно, чужой `@bot` игнорируется, у другого участника своё окно | `test_shop_and_addressed_command_open_one_panel_via_dispatcher` | PASS |
| 2 | Все пять товаров: карточка, серверная цена, кнопки, отсутствие заказа/счёта при просмотре; «Личность» — два реальных способа | `test_each_product_card_shows_server_price_and_buttons` (6 параметров), `test_personality_section_offers_both_real_ways` | PASS |
| 3 | Кнопка оформления каждого товара собирает обязательный параметр (описание/цель/фото/пакет) и не выставляет счёт | `test_start_button_collects_the_required_parameter` (6 параметров) | PASS |
| 4 | Цена: положительная = платно; явный 0 = бесплатно; отсутствие настройки = free; выбранный платный режим без цены = INVALID (не free); отсутствие цены разового действия = INVALID | `test_positive_price_is_paid_for_every_product`, `test_explicit_zero_is_free_for_every_product`, `test_unset_price_regimes_are_explicit_not_implicit_zero`, `test_missing_one_shot_action_price_is_not_free` | PASS |
| 5 | Владелец/глобальный admin: к оплате 0 (`ADMIN_BYPASS`), публичная цена не переписывается; обычный chat-admin платит полную цену — для каждого товара | `test_owner_is_free_but_chat_admin_pays_every_product` (6 параметров) | PASS |
| 6 | Платный checkout каждого товара: сумма счёта = серверная цена, до оплаты нет ledger/эффекта; после оплаты ровно один `PAYMENT_CREDIT`, заказ в очереди | `test_paid_checkout_matrix_uses_server_price_and_single_ledger_fact` (6 параметров) | PASS |
| 7 | Бесплатный и owner-checkout каждого товара: без счёта и ledger, `ZERO_PRICE`/`ADMIN_BYPASS`, запуск в очереди; обычный chat-admin получает счёт | `test_free_owner_and_chat_admin_checkout_are_distinct_for_each_product` (6 параметров) | PASS |
| 8 | Отмена, expiry и отказ pre-checkout: нет опроса/бана/ledger/эффекта, worker ничего не исполняет. Отказ проверен на **свежем awaiting-заказе** с завышенной суммой и явной причиной `AmountMismatchError`; корректная сумма тем же путём одобряется (положительный контроль) | `test_cancel_expire_and_refused_precheckout_never_execute` | PASS |
| 9 | Параллельные покупатели и изоляция: отдельные заказы; одновременный повтор того же charge даёт один ledger-факт; второй покупатель не получает чужой пакет и позже получает свой; outbox пуст | `test_two_buyers_are_isolated_and_replayed_charge_is_not_credited_twice` | PASS |
| 10 | Перезапуск продукта: пакет изображений (3 кредита) сохраняется, повторная оплата не ставит второй job и не начисляет второй лот, заказ остаётся DELIVERED | `test_image_pack_is_durable_across_restart_without_double_grant` | PASS |
| 11 | Web-витрина: payload всех товаров совпадает с серверным каталогом (цены, пакет, one-shot kick), бесплатный вариант отражается как `free_zero` | `test_web_catalog_payload_matches_the_same_server_catalog` | PASS |
| 12 | Web checkout всех товаров: ручная форма модерации и **голосования** закрыта (`semantic_intake_required`, заказ/инвойс не создаются); personality/task/avatar/image используют тот же quote/цену; бесплатная личность авторизуется без Stars | `test_web_checkout_for_every_product_uses_the_same_quote` | PASS |

### Глубокие эффекты (переиспользованы существующие контракты)

Эти свойства проверены не новыми дублями, а действующими наборами, включёнными
в сводный прогон:

| Свойство | Тесты | Итог |
| --- | --- | --- |
| Личность: применение Core, восстановление, отмена, restart-идемпотентность | `test_shop_personality_task_effects.py::test_personality_purchase_applies_effective_core_and_restores`, `::test_personality_admin_cancel_restores_and_restart_is_idempotent` | PASS |
| Аватар: реальное применение глобального профиля, restore по expiry, restart без второго применения | `test_shop_avatar_effect.py::test_paid_avatar_applies_globally_and_records_audit`, `::test_expiry_restores_baseline_and_cleans_assets`, `::test_restart_after_applying_without_profile_change_releases_slot` | PASS |
| Image credits: суточная бесплатная квота на пользователя/чат, накопительные пакеты, атомарные резервы без overspend, commit/release, restart-баланс | `test_shop_image_credits.py::test_free_daily_is_per_user_and_per_chat`, `::test_package_grant_is_idempotent_and_accumulates`, `::test_concurrent_reservations_cannot_overspend`, `::test_restart_preserves_balance`, `::test_pack_effect_grants_credits_without_provider_call` | PASS |
| Модерация: semantic preview, invoice, оплата, публикация опроса, голосование, фактический kick и refund-компенсации | `test_commercial_path_law13_e2e.py` (A–K, 14 тестов) | PASS |
| Поручения: one-off/составное/отложенное/addressed, 10-шаговая последовательность, restart без повторного исполнения | `test_shop_personality_task_effects.py::test_task_one_off_multi_step_delayed_and_addressed_execute`, `::test_ten_step_sequence_is_generic_sender_receipts`, `::test_task_restart_does_not_double_execute` | PASS |
| Agentic-цикл: receipts, refs, события, restart, отмена/emergency stop | `test_shop_agentic_execution.py` | PASS |

## Найденные и исправленные проблемы (review findings F1–F6)

### F1. Evidence binding

Прежние raw-логи не были привязаны к точному кандидату. Теперь
`candidate-binding.txt` и этот раздел фиксируют `git rev-parse HEAD`, пустой
`git status --porcelain`, UTC-время, `git tree`, версии Python/pytest и sha256
затронутых файлов. Все прогоны выполнены на чистом дереве `eadb8bdcb` и
сохранены с именами тестов (`-v`) и списком node id. Тесты не ослаблялись.

### F2. Lease identity — реальный продуктовый дефект

Прежняя identity процесса опиралась на `psutil.Process.create_time()` с
допуском ±2 с. На виртуализированном хосте значение могло «плыть», и живой
процесс с тем же PID ошибочно считался мёртвым — его job мог быть украден
восстановлением. Тест маскировал это ручной подменой `foreign["started"]`.

Исправление в `services/shop_execution.py`:

* identity старта на Linux берётся из стабильного `/proc/<pid>/stat`
  (field 22 `starttime`, тики с загрузки), а не из `create_time`;
* совпадение starttime доказывает тот же процесс — допуск не нужен, живой
  процесс не может быть объявлен мёртвым;
* zombie определяется по state из того же `/proc`;
* legacy-строки с float `create_time` по-прежнему сверяются через psutil
  (вне Linux — прежний путь), recovery/steal-защита не ослаблена.

Тест `test_foreign_live_process_with_fresh_heartbeat_is_not_stolen` больше не
подменяет `started`. Добавлен регресс
`test_live_lease_identity_is_recognized_and_foreign_or_dead_is_not`: реальный
lease текущего процесса признаётся живым, чужой живой и мёртвый PID — нет.

### F3. Pre-checkout refusal

Отказ проверялся на инвойсе уже отменённого/истёкшего заказа, поэтому мог
срабатывать по статусу, а не по сумме. Теперь создаётся свежий
`awaiting_payment` заказ: корректная сумма одобряется (положительный контроль),
завышенная — отклоняется именно с `reason == "AmountMismatchError"`; ledger
остаётся пустым.

### F4. Web checkout `personality_vote`

Добавлен кейс target-scoped товара голосования: `shop_checkout` возвращает
`semantic_intake_required` и не создаёт заказ/инвойс. Формулировка «все товары»
для web checkout теперь соответствует матрице.

### F5. `FakeTelegramSession` и неизвестные методы

Неизвестный Bot API метод больше не возвращает фиктивный `True`: он
записывается в `session.unsupported` и поднимает `AssertionError`. Известные
методы (включая `AnswerPreCheckoutQuery`, который теперь пишет фактический
`ok/error_message`) работают как раньше; проверенные наборы не сломаны.

### F6. Утечки соединений

* `SQLiteAvatarStore`, создаваемый в `register_real_effects`, теперь
  принадлежит стеку и закрывается в `VoteSimStack.close`/`restart`.
* `DatabaseService.initialize()` закрывает предыдущее соединение перед
  повторным открытием (idempotent re-init больше не теряет aiosqlite).
* В `test_shop_personality_task_effects.py` добавлен autouse-teardown,
  закрывающий все `Stack` (db + store) даже без ручного `finally`.

Итог: в raw-логах всех трёх командованных прогонов и сводного прогона **нет**
`leaked aiosqlite connection(s)`.

### Важное уточнение семантики цены

Формулировка «отсутствие цены = не free» верна для **выбранного платного
режима без значения** (`pricing_mode=fixed/tiers`, цена не сохранена) и для
**разового действия модерации без собственной цены**: это `INVALID`, продажа
закрыта, а не 0. При этом товар вообще без сохранённой цены и без платного
режима остаётся legacy/default-free (`0`) по действующему решению владельца
2026-12-04. Оба режима проверены отдельно; смешивать их нельзя.

## Что осталось непроверенным (GAP)

* Реальный Telegram: доставка сообщений/инвойсов, официальный клиент, кнопки,
  reply, пуш-уведомления и фактический экран «Тестовой» — недоступны; текущая
  проверка использует существующий `FakeTelegramSession` как симуляцию Bot API.
* Реальные Stars и Telegram Test Server: не списывались. Финансовый факт
  входит через настоящий `handle_successful_payment`; это проверка денежной
  логики, не реального платежа.
* Рендер Mini App/TMA в браузере и визуальная приёмка — отдельный GAP;
  здесь проверены реальные FastAPI endpoint-функции, payload и серверный
  checkout, а не DOM/вёрстка.
* Реальный L1/Writer с естественным языком: в изолированном прогоне нет
  настроенной модели. Семантические сценарии используют штатные handler-ы с
  замороженными typed intents/планами; это честно указано в существующих
  тестах `test_shop_natural_purchase.py`/law13.
* Реальный внешний генератор изображений и профиль аватара: не вызывались.
  Проверен пакет кредитов без `resume_prompt` (провайдер не дергается) и
  реальный `image_credits`/эффект начисления; художественное качество и
  совместимость API — отдельная live-проверка.
* Модерация в реальном чате с настоящим кворумом — GAP; здесь используется
  изолированный виртуальный Telegram и управляемое время.
* Вне командованных наборов `tests/test_voting_engine_electorate_removal.py`
  имеет 2 падения, воспроизводимые на исходном HEAD без этих изменений
  (pre-existing baseline, не связаны с shop acceptance).

## Изменённые файлы

* `services/shop_execution.py` — достоверная lease identity через стабильный
  `/proc/<pid>/stat` starttime (F2).
* `services/database.py` — `initialize()` закрывает предыдущее соединение,
  устранена утечка при повторной инициализации (F6).
* `tests/test_shop_acceptance_virtual_e2e.py` — сводный acceptance-набор
  (56 тестов): свежий pre-checkout отказ (F3), web-кейс `personality_vote`
  (F4), корректное владение avatar store (F6).
* `tests/support/vote_simulation.py` — тестовая инфраструктура:
  `EditMessageText`/`active_usernames`, честный raise для неизвестных методов
  (F5), закрытие avatar store (F6).
* `tests/test_shop_ui_backend.py` — lease-тест без ручной подмены identity +
  регресс live/foreign/dead (F2).
* `tests/test_shop_personality_task_effects.py` — autouse-teardown соединений
  (F6).

## Сохранённые артефакты

Каталог: `evidence/shop-acceptance-virtual-2026-12-11/`.

* `README.md` — этот отчёт.
* `candidate-binding.txt` — HEAD/tree/status/timestamp/sha256/versions (F1).
* `pytest-acceptance-raw.txt` — 736 passed, `-v` (имена тестов).
* `pytest-acceptance-file-raw.txt` — 56 passed, `-v`.
* `pytest-ui-backend-raw.txt` — 33 passed, `-v`.
* `pytest-acceptance-nodeids.txt` — список node id acceptance-набора.
* `pytest-all-shop-raw.txt` — 1616 passed (весь `tests/test_shop_*.py` без
  JS-меню), без утечек.
* `pytest-shop-menu-js-raw.txt` — 2 passed.

Временные БД/каталоги создавались в `tmp_path` pytest и удалены автоматически.
Production, реальные Stars, секреты и `opencode.jsonc` не затрагивались.

## Проверка эквивалентности кандидата

Протестированное дерево — `eadb8bdcb` (clean). Коммит evidence меняет только
`evidence/shop-acceptance-virtual-2026-12-11/`. Перед коммитом снята проверка:

```
git diff --quiet HEAD -- services tests && echo "code/tests identical"
-> code/tests identical (yes)
git diff --stat HEAD   # только файлы evidence/
```

Фактический вывод (список изменённых путей и `git diff --stat`) добавлен в
`candidate-binding.txt`; `services/` и `tests/` идентичны проверенному
кандидату. Проверить повторно: `git diff --quiet eadb8bdcb HEAD -- services
tests`.
