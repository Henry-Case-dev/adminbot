# P0 integration 2.58.386 — group delivery + unified free pricing

**Статус:** интеграция двух urgent P0 hotfix-веток на production-базе `2.58.385`
подготовлена для независимого ревью/релиза. Deploy, изменение версии,
production-запись и live Telegram не выполнялись. Orchestrator выполняет finish.

## Интеграция

- База: `4ca7ea6f07f97ca1148653d16625b1392bcc2627` (код 2.58.385).
- Ветка: `release/2.58.386-hotfix`.
- Delivery: `hotfix/p0-group-delivery` = `0af886b46466e7108114f097c3f03e178047c415`
  (product `6e2ba04e071251ec41dae5c6af1005f7261b9d98`).
- Pricing: `hotfix/p0-free-pricing` = `f194bbc9cd5c74b720bba5e36af67ba81750c59f`.
- Merge commit: `f21da833ef3a3d39c33cc5604f0e5b604a6c87ee`.
- Product/merge tree: `bb4b2f0343442d91ac624d89d8ccbf7432e1a981`.
- Содержимое обеих веток включено полностью; `git merge --no-commit` выполнен
  без текстовых конфликтов (octopus/simple merge, автоматически).

### Пересечения и разрешения

- `plans/ADMINBOT-P0-GROUP-DELIVERY-AND-FREE-PRICING.md` и
  `plans/owner_inputs/2026-12-24-p0-group-delivery-amendment.md`: одинаковые
  файлы в обеих ветках (sha256 совпал), включены без изменений.
- `AGENTS.md`: изменён только pricing-веткой; §3 содержит оба постоянных
  правила — единая цена/отсутствие цены vs сбой чтения и группу/тему,
  независимость личного меню при публичности действий/результатов, ЛС только
  как fallback при технической недоступности, приватность платёжных реквизитов,
  запрет подгонки под чат/слово/услугу.
- Delivery затрагивает `handlers/shop_panel.py`, `handlers/shop_votes.py`,
  `services/shop_window_delivery.py`; pricing — `services/shop_panel.py`,
  `services/shop_catalog.py`, `services/shop_config_migrations.py`,
  `services/shop_moderation_intake.py`, `services/shop_orders.py`,
  `web/api/shop.py`. Пересечения кода нет; общий Telegram-транспорт и
  `send_personal_message` используют одну ветку `services/shop_window_delivery`,
  а ценовой слой остаётся в `services/shop_catalog`.
- Amendment проверен по интегрированному коду и тестам: персональное меню —
  независимое ephemeral-меню инициатора в исходной группе/теме; DM-fallback
  только при технической невозможности группового персонального канала;
  публичные шаги и результаты (инициатор, цель, действие, голосование, итог,
  исполнение) остаются публичными в группе; никакой искусственной секретности
  или обезличивания; платёжные данные/счёт не публикуются в группе.

## Исправление review blockers (2.58.386, текущий кандидат)

- **Blocker 1 — cross-chat legacy window/session ids.** Выбор/редактирование/
  удаление/нейтрализация/снятие клавиатуры legacy-указателей теперь сверяется
  с durable delivery scope: `services/shop_panel_store.py` хранит
  `deliveries_by_telegram_id`/`telegram_id_scope_conflict` по всем ordinary
  delivery-записям (включая cleaned/historical), `legacy_public_windows`
  исключает конфликтующие записи; `handlers/shop_panel.py` применяет общий
  guard ко всем retire/edit/neutral/keyboard/sweep/close/pick-session путям и
  выбирает scope реестра по фактическому delivery (private → ЛС, group
  ephemeral/public — исходный чат/тема). Старый private id под групповой
  записью остаётся инертным и не удаляет/не редактирует обычное сообщение
  группы; тот же id по-прежнему закрывается в private scope; обычная
  same-scope очистка legacy group-окон/сессий сохранена.
- **Blocker 2 — corrupt stored product/action/tier/mode fields.** В
  `services/shop_catalog.py` добавлен общий fail-closed разбор сохранённых
  commercial-полей до нормализации default-free/missing-price: present-invalid
  `price_xtr`/`pricing_mode`/`tiers` (product local/global, `billing` для
  image, action local/global) даёт `PriceState.INVALID` (`invalid_price`/
  `invalid_mode`/`invalid_global_mode`/`invalid_tiers`), не создаёт free
  authorization и не скрывается явным `free`/`payment_mode=free`; truly
  absent/пустые/явные 0/NULL остаются free, валидные stale legacy-ключи после
  миграции по-прежнему игнорируются. Покрыты moderation one-shot/long,
  `moderation_reference`, task/personality/vote/avatar/image и legacy
  payment-mode чтение.
- **Probe before/after (review probes, изолированно):** delivery
  `probe_delivery_registry.py` после исправления: `private_sends []`,
  `ephemeral` 2 в группе/теме, `edited/deactivated/deleted_ordinary []`,
  повторный запрос `second_ephemeral 2` и `registry_after message_id=555`;
  (скрипт завершается предсуществующим `stack.close()` AttributeError уже
  после печати результата). Pricing `probe_pricing_matrix.py`:
  `corrupt_product_price_local/global` → `invalid/fixed/invalid_price`
  (`chat_product`/`global_product`), `corrupt_product_mode_local/global` →
  `invalid_mode`/`invalid_global_mode`, `corrupt_action_price_*` остаются
  `invalid_price`; все валидные случаи free/paid (`no_price`, `kick0/NULL`,
  `legacy_free`, `payment_free`, `kick25`, `global_kick60`) без изменений.

## Combined checks / probes (изолированная среда)

Python/venv: `/scratch/r05-venv312/bin/python` (aiogram 3.34.0 в test venv;
production 3.31.0 с фактическими ephemeral-полями проверен read-only в
delivery recon ветки). Telegram/Stars и LLM — управляемые fake-границы;
обработчики, каталог/цены, intake, заказы, голосование, worker и доставка —
реальные.

- Новые тесты обеих веток (включая regression-тесты обоих blockers) +
  интеграционный файл:
  `tests/test_p0_group_delivery_2026_12_24.py` (17),
  `tests/test_p0_free_pricing_2026_12_24.py` (32),
  `tests/test_p0_hotfix_integration_2026_12_24.py` (2) → **51 passed**.
- Delivery-focused affected наборы после исправления: group delivery +
  `test_shop_panel` → **70 passed**; `shop_private_windows_2026_12_23`,
  `shop_window_cleanup_03`, `shop_window_lifecycle_02`,
  `shop_interface_lifecycle_rev14` → **93 passed**; интеграционный и
  delivery-спутники (`test_p0_hotfix_integration`, `shop_moderation_intake`,
  `shop_vote_effects`, `shop_vote_result_delivery`,
  `moderation_numeric_target_plain_2026_12_14`, `shop_visual_now`,
  `shop_window_float_acceptance_01`, `audit_addressee_unmute_shop_2026_12_23`,
  `shop_acceptance_virtual_e2e`, `shop_pending_input_plain_2026_12_12`) →
  **266 passed**.
- Pricing-focused набор (`test_p0_free_pricing`, `moderation_342_regressions`,
  `moderation_pricing_arch_01`, `shop_chat_config_core`,
  `shop_config_simplification_359`, `shop_price_display_349_01`,
  `shop_settings_ux_corrective_362`, `shop_owner_free_privilege_01`,
  `shop_admin_inheritance_reset`) → **229 passed**. Три падения
  `commercial_path_parity_01` (`target_source_unavailable` в participant
  directory до расчёта цены; 3 failed, 13 passed) и 10 падений
  `commercial_path_law13_e2e` (17 passed всего с parity; те же имена падений
  подтверждены на базе `4ca7ea6f` без изменений) — предсуществующий baseline,
  не вызваны интеграцией/исправлением и не исправлялись. Отдельное
  предсуществующее падение
  `test_shop_live_corrective_01.py::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only`
  воспроизводится на `3a77421a7` при откате `services/shop_catalog.py` к HEAD.
- `py_compile` изменённых Python-модулей (`handlers/shop_panel.py`,
  `services/shop_panel_store.py`, `services/shop_catalog.py`) — OK;
  `node --check web/app.js` — OK; `git diff --check` — OK.
- Delivery before/after probe
  (`evidence/p0-group-delivery-free-pricing/delivery/probe_before_after.py`):
  `_ephemeral_supported` на aiogram 3.31.0 `False → True`; групповой запрос со
  старым private-окном `old_private_edits 1 → 0`, `ephemeral 0 → 1`, private
  sends 0; полный отказ транспорта `public 0 → 1`, текст
  «Не получилось открыть меню здесь.».

### Cross-area real-path probe (`test_p0_hotfix_integration_2026_12_24.py`)

1. **Incoming group Update → цена/резолв → персональное меню → голосование →
   результат/исполнение.** Настоящий `aiogram.Dispatcher`/`Update` с
   `/shop buy moderation …` в форумной теме, production-like free catalog
   (нет применимой цены → 0 Stars), реальный `ShopCatalog`/intake/сервис/
   lifecycle/worker/delivery:
   - персональная карточка — ephemeral в исходной группе/теме (`chat_id`
     группы, `message_thread_id=7`), получатель только инициатор, текст
     «Кикнуть @u5005? … Бесплатно», кнопка «Начать голосование»; публичных
     сообщений/ЛС до подтверждения нет, счёта нет;
   - подтверждение callback создаёт заказ `authorized_unpaid`/`zero_price`:
     `payment=None`, `reservation_until=None`, invoices `[]`, ledger balance 0,
     записей ledger нет;
   - worker публикует публичный опрос в группе с целью U5005; голоса 2 за / 1
     против; итог `executed/approved/applied`, реальный kick (ban+unban),
     заказ `delivered`;
   - публичные сообщения — только в группе; итог содержит инициатора (#7001),
     цель (U5005), действие (Кик), счёт голосов (2 за, 1 против) и факт
     исполнения; в публичных сообщениях нет «Оплатить», «★», персонального
     кода/меню; все ephemeral-сообщения — только группа/тема.
2. **Fallback только при технической невозможности + отсутствие публичной
   утечки.** При технически недоступном ephemeral-транспорте персональное меню
   уходит в ЛС (обычному пользователю разрешено), публичных сообщений нет. При
   одновременном отказе ЛС — ровно один нейтральный публичный ответ в
   исходной группе/теме на исходную реплику (`message_thread_id=7`,
   `reply_to_message_id=601`), без цены/«Бесплатно», цели, действия, платёжных
   данных и персонального токена; кнопка «Открыть меню» — безопасная общая
   deep-link (`?start=shop`, без `shop_`-токена).
3. **Сохранение цены/прав:** pricing matrix/probes подтверждают: нет цены →
   `0` Stars; legacy `pricing_mode=free` и `payment_mode=free` → `0`; явные
   0/NULL → `0`; kick 25 / global paid+kick60+inherit → `25/60`; соседний
   платный чат сохраняет тариф; corrupt/нечитаемая конфигурация/незавершённая
   миграция/disabled/unknown не дают free; explicit newer paid восстанавливает
   сохранённый тариф действия; частичное обновление не сбрасывает тариф.

## Границы приёмки и residual

- **Проверено локально/изолированно:** интеграция механизмов обеих веток,
  комбинированный пользовательский путь группы с бесплатной модерацией,
  публичность результатов, ephemeral-меню, DM-fallback только по технической
  причине, нейтральный публичный fallback без утечек, отсутствие счёта/резерва/
  списания/фиктивной оплаты, сохранение платного соседнего чата, различение
  отсутствия цены и сбоя конфигурации, регрессии затронутых наборов.
- **Не проверено live:** реальный Telegram Web/клиент, фактическая видимость
  ephemeral, 15-секундное окно callback/ephemeral Bot API, реальный Stars/
  голосование/санкция на выделенном аккаунте, production deploy/версия.
- **Residual:** 3 предсуществующих падения `commercial_path_parity_01` и 10
  предсуществующих падений `commercial_path_law13_e2e` воспроизводятся на базе
  `4ca7ea6f`; предсуществующее падение `test_shop_live_corrective_01.py`
  воспроизводится на HEAD кандидата; старые private-окна в production не
  мигрируются (не перехватывают новые групповые запросы); доставка ephemeral
  не гарантируется клиентом и покрыта серверной очисткой/повторным открытием;
  историческая формулировка сообщения инцидента в production логах отсутствует.
