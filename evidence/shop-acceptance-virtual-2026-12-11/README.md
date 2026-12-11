# SHOP-ACCEPTANCE-01 — виртуальная приёмка всех товаров магазина

Задача: `SHOP-ACCEPTANCE-01`, P0. База: `2.58.343` (52f68ff4b) + docs
commits. Worktree: `/home/node/.local/share/opencode/worktree/76e8b5/shop-accept`.
Продуктовый код не изменялся: только тесты, тестовая инфраструктура и evidence.

## Что именно проверено и чем

Основной новый набор: `tests/test_shop_acceptance_virtual_e2e.py` — **56 тестов**.
Реальные `aiogram.Dispatcher`, `Message`/`CallbackQuery`/`Update`, `Bot` за
`FakeTelegramSession`, реальные `handlers.shop_panel`, `ShopPaymentService`,
`OrderService`, `SQLiteShopStore`, `ShopVoteStore`, `ShopVoteLifecycle`,
`action_grants`, `ShopOrderExecuteWorker`, `image_credits` и эффекты товаров.
Виртуальны только Telegram Bot API (включая Stars-инвойсы и эффекты), внешний
генератор изображений и профиль аватара; настоящие Stars/Telegram Test Server
не использовались.

Сводный прогон (16 ключевых файлов, включая новые тесты и глубокие эффекты):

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
  tests/test_shop_ui_backend.py -q
```

Результат: **735 passed**, exit 0. Сырой лог:
`pytest-acceptance-raw.txt`.

Весь набор `tests/test_shop_*.py` (1615 тестов; JS-меню отдельно):

```
python -m pytest tests/test_shop_*.py -q \
  --ignore=tests/test_shop_menu_behavior_js.py
-> 1615 passed, exit 0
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
| 8 | Отмена, expiry и отказ pre-checkout для всех товаров: нет опроса/бана/ledger/эффекта, worker ничего не исполняет | `test_cancel_expire_and_refused_precheckout_never_execute` | PASS |
| 9 | Параллельные покупатели и изоляция: отдельные заказы; одновременный повтор того же charge даёт один ledger-факт; второй покупатель не получает чужой пакет и позже получает свой; outbox пуст | `test_two_buyers_are_isolated_and_replayed_charge_is_not_credited_twice` | PASS |
| 10 | Перезапуск продукта: пакет изображений (3 кредита) сохраняется, повторная оплата не ставит второй job и не начисляет второй лот, заказ остаётся DELIVERED | `test_image_pack_is_durable_across_restart_without_double_grant` | PASS |
| 11 | Web-витрина: payload всех товаров совпадает с серверным каталогом (цены, пакет, one-shot kick), бесплатный вариант отражается как `free_zero` | `test_web_catalog_payload_matches_the_same_server_catalog` | PASS |
| 12 | Web checkout: ручная форма модерации закрыта (`semantic_intake_required`); personality/task/avatar/image используют тот же quote/цену; бесплатная личность авторизуется без Stars | `test_web_checkout_for_every_product_uses_the_same_quote` | PASS |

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

## Найденные проблемы

### Дефект продукта

Не найден: в проверенной виртуальной матрице продуктовый код отработал
согласно контракту, падающих продуктовых тестов нет.

### Найден и исправлен дефект тестовой инфраструктуры (не продукта)

`test_shop_ui_backend.py::test_foreign_live_process_with_fresh_heartbeat_is_not_stolen`
падал только в полном прогоне (1614 passed, 1 failed). Причина — не логика
продукта, а два хрупких допущения теста:

1. `_PROCESS_STARTED`, снятый при импорте модуля, на этой виртуализированной
   машине отличался от текущего `psutil.Process(pid).create_time()` более чем
   на 2 с (допуск проверки переиспользования PID). Живой процесс с тем же PID
   выглядел «мёртвым».
2. Heartbeat-порог `stale_seconds=1` в полном прогоне мог истечь между claim и
   `recover()` из-за нагрузки, хотя heartbeat был свежим.

Исправление только тестовое: lease для сценария получает фактическое
`create_time()` текущего процесса, а проверка использует длинное stale-окно;
продуктовые `_pid_alive`/lease не менялись. После исправления:
`tests/test_shop_ui_backend.py` — 32 passed; полный набор — 1615 passed.
Это зафиксировано как хрупкость теста, а не как подтверждённый продуктовый
дефект.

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

## Изменённые файлы

* `tests/test_shop_acceptance_virtual_e2e.py` — новый сводный acceptance-набор
  (56 тестов).
* `tests/support/vote_simulation.py` — только тестовая инфраструктура:
  запись `EditMessageText` (для проверки панели через Dispatcher) и
  `active_usernames=[]` в `GetMe` (штатный разбор `/shop@adminbot`).
* `tests/test_shop_ui_backend.py` — детерминированность lease-теста (см. выше),
  продуктовый код не менялся.

## Сохранённые артефакты

Каталог: `evidence/shop-acceptance-virtual-2026-12-11/`.

* `README.md` — этот отчёт.
* `pytest-acceptance-raw.txt` — 735 passed.
* `pytest-all-shop-raw.txt` — 1615 passed (весь `tests/test_shop_*.py` без
  JS-меню).
* `pytest-shop-menu-js-raw.txt` — 2 passed.

Временные БД/каталоги создавались в `tmp_path` pytest и удалены автоматически.
Production, реальные Stars, секреты и `opencode.jsonc` не затрагивались.
