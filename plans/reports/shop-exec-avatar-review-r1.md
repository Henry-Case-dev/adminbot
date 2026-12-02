# SHOP-EXEC-AVATAR — независимое ревью r1

- Дата: 2026-12-04
- Reviewer: независимый Reviewer (без правок продукта)
- Вердикт: **NEEDS_FIXES** (одно блокирующее замечание F1; F2 обязательна к исправлению при сборке релиза)

## 1. Точный кандидат

| Поле | Значение |
|---|---|
| Ветка | `shop-exec-avatar` |
| Base | `47d399e2257c8e152bd80a901960d116de2223a0` (2.58.295, schema v53) |
| Product | `ef5f8f812e1ecd4486a3780849bb5205929521da` |
| Product tree | `505cb33b1352d12a4d95deb566b2ce16df388391` (совпал) |
| Evidence | `73ae86b54bc0019f3abd003c7499aa9c75530698` (docs-only) |
| Worktree | `...\epic-living-personality-87cdd6f210cf-591eaaad`, clean |
| Ancestry | `47d399e22` — предок `ef5f8f812`; ровно 2 коммита (product + evidence) |

Diff base..product — только 8 файлов: `bot.py`, `handlers/shop.py`, `handlers/shop_avatar.py`, `services/database.py`, `services/shop_avatar.py`, `services/shop_avatar_effect.py`, `tests/test_shop_avatar_effect.py`, `tests/test_shop_durable.py`. Правок `web/`, чужих handlers и несвязанных модулей нет. Изменения `bot.py` локализованы регистрацией через существующий `_shop_register` (`services.shop_execution.register_effect`) и вызовом `AvatarLifecycle.sweep()` из существующего `_shop_worker_loop`; второго планировщика/воркера нет.

## 2. Что проверено и чем

### 2.1 Реальный путь исполнения
- `ProductKey.AVATAR` регистрируется в существующем `ShopEffectRegistry`; исполнение идёт через существующий `ShopOrderExecuteWorker`, grants (`managed_action_gate`, `consume_for_action`) и `ShopPaymentService` (invoice / `authorize_free`). Отдельной оплаты/грантов нет.
- Профиль меняется только `Bot.set_my_profile_photo(InputProfilePhotoStatic)`; `remove_my_profile_photo` есть, групповой `setChatPhoto` не используется. Установленный aiogram 3.31.0 реально содержит `Bot.set_my_profile_photo`, `Bot.remove_my_profile_photo`, `InputProfilePhotoStatic` (проверено импортом, не только тестом).
- Baseline до оплаты: `current_photo(with_bytes=True)` скачивает фактический профиль и сохраняет байты в существующий managed-каталог `image_generation.artifact_dir()/avatar` + `mca_media_assets` (`avatar_baseline`); file_id не является единственным источником восстановления. При отсутствии baseline покупка отклоняется (`AvatarBaselineUnavailable`).
- Идемпотентность: `effect_produced:<asset>` checkpoint до `set_photo`; после ответа API профиль сверяется по `file_unique_id`; повторный проход не применяет второй раз. Тесты `test_restart_reconciles_applied_profile_without_second_apply`, `test_second_worker_tick_after_delivery_does_not_reapply` подтверждают.
- Один глобальный слот: частичный уникальный индекс по открытым статусам. Независимый SQL-пробник: второй открытый INSERT падает `UNIQUE constraint failed`, после терминального статуса новый открытый INSERT разрешён.
- Миграция: независимый пробник на симулированной v53 БД (удалены avatar-таблицы, `user_version=53`, есть строка `shop_idempotency`) — двойной `_run_migrations()` даёт `user_version=56`, строка `sentinel` сохранена, созданы `shop_avatar_sessions`/`shop_avatar_events`. Существующие шаги не редактировались; DDL аддитивный.

### 2.2 Цена/доступность
- NULL/unset цена аватара → бесплатно, без invoice/secret/Stars; явный 0 → бесплатно; >0 → Stars; admin bypass → бесплатно. Проверено тестами `missing_price_is_free...`, `explicit_zero_price...`, `free_avatar_does_not_require_payload_secret`, `admin_free_run...`. `ShopCatalog` не редактировался: при полностью незаданных `avatar.price_xtr`/`tiers` сервис строит локальный zero-price `ShopCatalog` только для заказа аватара; доступность (`enabled`, module, executor, membership, slot) берётся из реального контекста. Сохранённые явные 5/15 не переписываются.
- Ограничение: глобальная семантика §1 для остальных товаров в этой ветке не меняется (factory tiers остаются). Это делает отдельный кандидат (в sibling-ветке `shop-exec-image-credits` уже есть `SHOP-PRICE-FREE-SEMANTICS-01`); при сборке проверить, что общая семантика действительно применена.

### 2.3 Тексты/скоуп
- Превью содержит выбранное изображение (или текстовый fallback), срок, цену и обязательное предупреждение «Аватар изменится во всех чатах… а не только в этой группе»; invoice description тоже содержит это предупреждение.
- Пользовательские тексты без reason code/order id/payload; финансовые состояния §11 отображены. Повторный confirm не создаёт второй invoice.

### 2.4 Тесты (воспроизведено)
- `tests/test_shop_avatar_effect.py`: **39 passed**.
- 14 файлов action/shop (без avatar, без `test_action_control_api`): **408 passed, 1 failed**.
- 15 файлов (с `test_action_control_api`): **422 passed, 1 failed**.
- Единственный падающий — `test_action_grants.py::test_migration_adds_grants_schema_at_next_free_version` (`latest == 52` vs `53` на base, `56` на candidate). На base тот же тест падает (`assert 53 == 52`) — подтверждённый base-red, не новый.
- Три других «base-red» из evidence (`test_action_runtime_authorization`, два `test_action_runtime_e2e`) в моих прогонах проходят и на base, и на candidate (в изоляции и в составе action+shop наборов). То есть материал «новых падений нет» подтверждён; формулировка evidence «те же 4» не воспроизвелась — расхождение в доказательстве, не дефект продукта.
- `py_compile` изменённых файлов — exit 0; `git diff --check` — clean; импорт `handlers.shop`, `handlers.shop_avatar`, `services.shop_avatar_effect`, `services.database` — ok; шаги миграции содержат 53 и 56.
- Изменение `tests/test_shop_durable.py` (`== 53` → `>= 53` в 4 местах) обосновано аддитивным шагом; содержательные проверки таблиц/индексов/данных/`steps[53]` сохранены. Удаления тестов ради зелёного нет.

## 3. Замечания

### F1 — BLOCKING: нет восстановления сессий `applying`/`restoring` после рестарта
- Ожидалось: после перезапуска/падения процесса незавершённое применение или восстановление аватара доводится до терминального состояния либо повторяется; слот освобождается; baseline восстанавливается (§23 «Восстановление состояния после перезапуска», §8.3 «После окончания срока … восстановление»).
- Фактически: `AvatarLifecycle.sweep()` выбирает только `previewed`/`checkout` (stale), `restore_attention` и `applied` (expired). Статусы `applying` и `restoring` не выбираются ни одним запросом. Независимый пробник: две сессии `applying`/`restoring` с истёкшим `expires_at` → `sweep_results=[]`, статусы остались `applying`/`restoring`.
  - Падение после `_mark(APPLYING)` и до `checkpoint(effect_produced)`: worker видит `CHECKPOINT_EFFECT_STARTED` и по общей семантике завершает заказ `outcome_unknown`, **не вызывая** handler; сессия остаётся `applying`.
  - Падение внутри `_restore` после перевода в `restoring`: job нет, повторного выбора нет.
- Влияние: частичный уникальный индекс навсегда удерживает глобальный слот (новая покупка получает «Сначала завершится текущее изменение аватара»), а в случае `restoring` временный аватар может остаться после окончания оплаченного срока. Выход — только ручная правка БД.
- Требуется: в maintenance восстанавливать/доводить `applying` и `restoring` (сверить фактический профиль с baseline/applied, финализировать или перевести в `restore_attention`/failed с очисткой и освобождением слота) + тест на рестарт с такими строками. После исправления — повторное ревью затронутого инварианта.

### F2 — ASSEMBLY (обязательно до production): коллизия версии миграции и неверный rollback
- Фактически: `_SCHEMA_VERSION_SHOP_AVATAR = 56`; sibling-кандидат `shop-exec-image-credits` тоже `_SCHEMA_VERSION_IMAGE_CREDITS = 56`; `SHOP_VOTES = 55`; `MANAGED_DIRECTIVES = 54` (release-2.58.296).
- Требуется при сборке: `v54 directives → v55 votes/moderation → v56 credits → v57 avatar`; rollback для собранного v57 — `user_version = 56`.
- Отдельно: в самой ветке docstring/evidence указывают rollback `user_version = 55`. Для standalone-ветки это неверно (предыдущая версия — 53); в собранном релизе 55 пропустит шаги 54–56 при последующем деплое. Исправить текст rollback (standalone 53; assembled 56) вместе с перенумерацией.

### F3 — NON-BLOCKING / integration: общий panel-путь может взять оплату за аватар без изображения/baseline
- `start_purchase(ProductKey.AVATAR)` (общий checkout) не требует изображения; executor затем падает `source_missing` и возвращает Stars. Это честный отказ, но §8.3 требует проверить baseline **до** оплаты. Собственный `/shop`-путь это делает; panel-путь — нет.
- При сборке: либо панель вызывает `AvatarPurchaseService` (preview/baseline до оплаты), либо серверно требует payload для AVATAR. Дополнительно: `normalize_product_payload` в credits-ветке принимает `media_ref` только строкой; executor понимает `file_id`/`asset_id` строки и `media_ref` словарь — панель должна слать `file_id`/`asset_id` либо расширить passthrough.

### F4 — NON-BLOCKING / ops: нет административного разрешения `restore_conflict`/`restore_attention`
- Конфликт/неудача восстановления намеренно удерживают слот, но реализованного admin-действия «сверить и освободить» в этой ветке нет. Долгосрочно глобальный аватар может остаться заблокированным. Закрыть в admin-lane (§9.1) до эксплуатационной готовности.

### F5 — NON-BLOCKING / nit: `price_label(None)` → «Цена не задана»
- Противоречит §1 («не отображать „Цена не задана — покупка невозможна“»), но в текущем UI недостижимо (`prepare` бросает `quote_missing`, если quote нет). Убрать/переформулировать при следующем касании.

### F6 — NON-BLOCKING / evidence: расхождение с заявленными base-red
- В evidence заявлены 4 base-red; воспроизведён только grants-red. Остальные 3 проходят на base и candidate в моих прогонах. Материальное утверждение «новых падений нет» подтверждено; поправить evidence для точности.

## 4. Ограничения проверки (честно)
- Реальная мутация профиля Telegram (`setMyProfilePhoto`/`getUserProfilePhotos`) не выполнялась: адаптер проверен unit-тестом с фейковым bot; API-методы подтверждены наличием в aiogram 3.31.0.
- Реальные Stars/refund не списывались: `successful_payment`, ledger и refund state — существующий тестовый harness.
- Web/Mini App UI не проверялся (это отдельные lanes).
- Миграция проверена на fresh DB и симулированной v53-копии, не на копии production DB.

## 5. Итог
Основной пользовательский путь аватара (preview → baseline → invoice/free/admin → grant → `setMyProfilePhoto` → reconcile → expiry restore), цена/скоуп/тексты и аддитивная миграция реализованы корректно и подтверждены тестами и независимыми пробниками. Однако F1 — реальный дефект восстановления после рестарта с постоянной блокировкой глобального слота (и возможным сохранением временного аватара) — требует исправления и повторного ревью. F2 обязательна к исправлению при сборке релиза.

**Вердикт: NEEDS_FIXES.**