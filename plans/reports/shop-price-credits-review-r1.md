# Review R1 — shop price semantics, free checkout, admin bypass, image credits v56

**Кандидат (product):** `582e958f5a9d35c37a2d78148d34446d70be8ac5`, tree `2fc4b8a871eee046e521526ecd8c47c1bd500e46`.
**Evidence-коммит кандидата:** `77a801c513affe6697d7b6905228d4dd3d104390` (docs-only assembly).
**База:** `47d399e2257c8e152bd80a901960d116de2223a0` (2.58.295, schema v53), merge-base подтверждён.
**Worktree:** `...\WorkspaceData\worktrees\c742e4de9e92c489\shop-exec-image-credits-bc2b695e7497-b0e9aa71`.
**Схема:** v53 → v56 (шаг `image_credits_v56`).
**Вердикт:** **NEEDS_FIXES** (3 блокирующих, 7 неблокирующих; детали ниже).

## 1. Точность кандидата и объём

- `git log`: `77a801c5` (docs) → `582e958f5` (product) → `47d399e2` (base). Рабочее дерево чистое.
- Изменено 69 файлов; **все** изменения находятся в `services/` и `tests/`.
  `web/`, `handlers/`, `bot.py` не тронуты (проверено `git diff --name-only`).
- Сервисный объём: `image_credits.py` (новый), `image_generation.py`, `shop_catalog.py`,
  `shop_service.py`, `shop_image_effect.py`, `shop_context.py`, `worker_budget.py`,
  `param_catalog.py`, `database.py`, `config_cache.py`. Вне темы правок нет.
- `git diff --check` — чисто; `compileall` (services + затронутые shop-тесты) — 0;
  `python -m tests.routes_contract --check` — оба CHECK OK.
- UI-проверки Playwright/Browser Use к этому кандидату неприменимы: UI-файлы не менялись,
  визуальный слой — отдельная lane. Это фактический пробел, а не «пройдено».

## 2. Семантика цены (catalog → evaluate → quote → checkout → service → ledger → grants → worker)

Проверено по коду и тестам, все слои используют одно состояние каталога:

| Вход | Результат | Подтверждено |
|---|---|---|
| NULL/unset/`""` | `CONFIGURED`, `price_xtr=0`, `PRICE_MISSING` отсутствует | `test_catalog`-набор, `test_shop_core::test_missing_price_is_free` |
| явный `0` | free, `ZERO_PRICE`, без invoice | `test_zero_price_package_is_explicit_free` |
| `>0` | `STARS`, точная сумма snapshot | `test_positive_price_package_uses_stars_authorization` |
| `-1/abc/True/3.5` | `INVALID`, `price_xtr=None`, `INVALID_PRICE`, продажа закрыта | `test_invalid_price_is_explicit_error_not_free` |
| `enabled=false` | недоступно независимо от цены | `test_availability_is_independent_from_price` |

- `FACTORY_STARTER_TIERS` удалён; неявных лестниц больше нет. Сохранённые владельцем
  значения `10/25/50/150` и `5/15` не меняются (`test_existing_nonzero_prices_are_unchanged`).
- `quote_freshness()` переведён на новую семантику; `create_invoice` по-прежнему требует
  `STARS` и `actual_price_xtr > 0`, нулевой счёт не выставляется.
- Наблюдение (не блокер): `web/api/shop.py` сохраняет ветки `price_missing`/`invalid_price`
  и не учитывает admin-bypass; ветка `price_missing` теперь недостижима. Это UI-lane,
  но при сборке релиза её нужно согласовать.

## 3. Бесплатный путь

- `start_purchase` → `quote.requires_stars == False` → `authorize_free` (без `_require_secret`,
  без invoice/pre-checkout) → `orders.authorize_free` (`AUTHORIZED_UNPAID`, `ZERO_PRICE`) →
  `_enqueue_after_paid` → `grants.issue_for_order` → `execution_queue.enqueue` → worker →
  эффект `image_generation` → durable grant пакета.
- Независимый прогон кандидата: `test_shop_image_credits.py` — **32 passed**; весь shop-набор
  (8 файлов) — **241 passed**. Тест `test_null_price_free_order_runs_real_executor_without_secret`
  проходит реальный `TaskJobExecutionQueue` + `ShopOrderExecuteWorker`: заказ `DELIVERED`,
  `paid_available == 3`, `entries_for_order() == []`, `outbox_entries() == []`, повторный
  `tick()` не начисляет второй пакет.
- Отмена бесплатного заказа остаётся `cancelled` («Бесплатный запуск отменён»), Stars-возврат
  не вызывается (существующий код `shop_orders.cancel`), фейковых платежей/выручки нет.

## 4. Admin bypass

- `ViewerContext.has_global_bypass = is_global_admin AND global_admin_acl` — титул Telegram сам
  по себе не даёт bypass; `authorize_free(admin_mode=True)` повторно проверяет
  `grants.is_global_admin(user_id, chat_id)` (серверный ACL).
- Bypass снимает **только** причины `PRICE_MISSING`/`INVALID_PRICE`; `PRODUCT_DISABLED`,
  `INVALID_SCOPE`, `TARGET_UNAVAILABLE`, `SLOT_OCCUPIED`, `VOTE_UNAVAILABLE`,
  `EXECUTOR_UNAVAILABLE`, `NOT_PERMITTED` остаются. Подтверждено
  `test_admin_bypass_*` и `test_admin_bypass_does_not_override_execution_safety`.
- При NULL/0/>0/invalid: `ADMIN_BYPASS`, `actual_price_xtr=0`, `list_price_xtr` сохраняет
  snapshot, ledger/выручка не пишутся (`test_pack_effect_grants_credits_without_provider_call`,
  `test_service_image_credits_summary_surface`).

## 5. Quote payload

- Добавлен `quote.terms["payload"]` для `personality`/`task`/`avatar`; текст не обрезается,
  типы проверяются до оплаты, `chat_id` обязан совпадать (`test_quote_preserves_typed_payload_*`,
  `test_invalid_payload_is_explicitly_unavailable`, `test_payload_chat_mismatch_is_rejected`).
- Независимая проверка: `SQLiteShopStore` закрыт и открыт заново — `terms["payload"]` сохраняется
  (1700 символов, `reply_to_message_id=5`). Персистентность в durable store работает.
- **Дефект (B3, блокирующий):** восстановление payload идёт через
  `ShopContextProvider._typed_target → normalize_target_params`, который отклоняет строку
  длиннее 256 символов. `normalize_product_payload` (без лимита) при этом не используется.
  Следствие: `context_for_order()` для personality/task/avatar с текстом > 256 символов
  возвращает `target=None`; `ShopPaymentService.start_purchase(target={...})` теряет payload
  ещё до quote. Это прямо противоречит заявленному «text is not truncated» и требованию
  «payload переживает quote → order → context после рестарта». Для текущего деплоя латентно
  (эффекты personality/task/avatar в этой lane не зарегистрированы → `executor_unavailable`),
  но контракт lane нарушен и исправляется одной строкой (валидировать payload через
  `normalize_product_payload`).
- Image-пакет: `terms` содержит `unit`, `pack_size`, `pricing_key`; `resume_prompt`,
  `origin_request_id`, `reply_to_message_id` — только при покупке из заблокированного запроса;
  покупка из витрины их не создаёт (`test_build_quote_freezes_resume_prompt_and_pack_size`).

## 6. Кредиты v56

- DDL: `image_credit_lots` (`order_id UNIQUE`, `quantity/consumed/reserved/revoked/frozen`),
  `image_credit_reservations` (`idem_key UNIQUE`, статусы reserved/committed/released/denied),
  `image_free_usage` (`PK(chat_id,user_id,day)`), 2 индекса; всё `CREATE ... IF NOT EXISTS`.
- Free-first по `(chat_id, user_id)`, `0` = безлимит и не расходует paid; paid FIFO по
  `created_at, lot_id`; списание слота лота — условный `UPDATE ... WHERE available > 0`,
  поэтому гонка не перерасходует (6 параллельных → 1 резерв, 5 deny).
- `commit` только из `reserved`, ровно один; `release` только из `reserved`, идемпотентно;
  free-release возвращает `used` того же дня; paid-release снимает `reserved` без debit.
- `balance` вычитает `reserved/frozen`; рестарт сохраняет остаток; grant идемпотентен по
  `order_id` и накопителен (`test_package_grant_is_idempotent_and_accumulates`).
- Списание — только после подтверждённой отправки: независимые тесты
  `test_delivered_generation_charges_credit_once` (повторная доставка не списывает второй раз),
  `test_failed_generation_releases_reservation`, `test_failed_delivery_releases_reservation`.
- Покрытия/инициатива/Vision не проходят через `produce_artifact` (`_cover_charge` отдельный),
  поэтому кредитный ledger ими не расходуется — подтверждено трассой, отдельного теста нет.
- **Неблокирующий дефект (N2):** резерв, оставшийся после жёсткого падения процесса или ошибки
  `commit_credit` между успешной отправкой и фиксацией, никем не сверяется: строка навсегда
  остаётся `reserved`, `paid_available` у пользователя молча уменьшается. Деньги не списываются
  дважды, но нужен stale-reservation reconciliation/админ-просмотр (XTR-24/25).

## 7. Миграция

- Шаг `MigrationStep(_SCHEMA_VERSION_IMAGE_CREDITS=56, "image_credits_v56", ...)` после v53;
  runner сортирует по version и применяет только `version > current`, поэтому сборка с v54
  (directives) и v55 (moderation) перед 56 корректна. В этом дереве других шагов 54–56 нет.
- Симуляция v53-копии: 53 → 56, shop-таблицы сохранены, ledger создан, в `schema_migrations`
  ровно одна строка v56; повторный `initialize()` — no-op. Данные не удаляются.

## 8. Тесты и QA

Воспроизведено независимо на кандидате:

| Набор | Результат |
|---|---|
| 8 shop-файлов (`test_shop_core/durable/enablement/image_credits/image_effect/ui_backend/union_grants/web`) | **241 passed** |
| `test_shop_image_credits.py` | **32 passed** |
| `compileall` + `routes_contract --check` | 0 ошибок / CHECK OK ×2 |
| Каталожные пин-файлы: `test_ia_inventory_round1025`, `test_round1025_f8_registry`, `test_cfg03_param_audit`, `test_settings_persistence_round1014`, `test_frontend_tab_mapping` | **18 failed / 86 passed** |
| Те же 5 файлов на базе `47d399e2` (временный worktree) | **7 failed / 97 passed** |

**Дефект (B2, блокирующий):** 11 новых падений относительно базы — `test_ia_inventory`
(`registry_keys_unchanged`, `counters_unchanged`), `test_round1025_f8_registry` (8 тестов,
включая `test_counts_frozen`, `test_rows_complete_no_empty`, `test_all_params_have_a_place`,
`test_check_passes_on_committed`, `test_check_subprocess_exit_zero`), `test_cfg03_param_audit`
(`test_counts_and_artifacts`). Причина: реестр 695 → 700, а `tests/fixtures/round1025/*`,
`plans/docs/param-registry-round1025.tsv` (695 строк), screen-map и генераторный fixture не
переизданы. В evidence это названо «pre-existing F1 debt» — фактически неверно: на базе эти
тесты зелёные. Остальные 7 падений (JS-маркеры `web/`, 2 consumer-coverage, rag-cap) —
базовые и к кандидату отношения не имеют.
Ослаблений утверждений в изменённых тестах не найдено: `== 695` заменён на модульный
`EXPECTED_REGISTRY_SIZE = 700`, семантика NULL→free обновлена честно; `test_action_grants`
ослаблен `==` → `>=` обоснованно (уникальность/порядок версии проверяется новым migration-тестом).

**Дефект (B1, блокирующий):** новый отказ `image_credits.reserve_credit` возвращает reason
`quota_exhausted`, но потребители уведомлений его не знают:
`capability_registry.failure_code_for_reason("quota_exhausted") == "unknown"`,
`image_denial_details()` добавляет предложение пакета только при `reason == "budget"`, а
`tool_router` добавляет строку сброса тоже только для `"budget"`. Независимый прогон:
`failure_message_for_reason("quota_exhausted")` → «Что-то сломалось по дороге к генератору…»
(`message.image_failure.unknown`), тогда как `"budget"` → корректный
`message.image_failure.quota_exhausted` + «Ещё 3 генераций… /shop buy image_generation».
То есть обязательный сценарий XTR-02/XTR-35 («второй запрос без paid → предложение пакета»)
сейчас отдаёт пользователю generic-ошибку без CTA. Это прямой продуктовый дефект, а не UI-текст:
и кодовый маппинг, и гейт подсказки находятся в этом кандидате.

## 9. Найденные проблемы

**Блокирующие**

- **SHOP-CRED-R1-B1** — исчерпание free-квоты без paid-кредитов сообщается как `unknown` и без
  предложения пакета. Ожидалось: `message.image_failure.quota_exhausted` + серверная подсказка
  `/shop buy image_generation` (цена/размер серверные, при выключенной продаже — без подсказки).
  Фактически: generic-текст отказа, CTA отсутствует. Затрагивает XTR-02, XTR-35, §4.7.
- **SHOP-CRED-R1-B2** — 11 новых красных тестов каталога/фикстур после +5 параметров; фикстуры,
  TSV и screen-map не переизданы, а evidence неверно классифицирует их как pre-existing.
  Ожидалось: каталог и сгенерированные артефакты консистентны, новых падений нет.
- **SHOP-CRED-R1-B3** — payload `text/description` длиннее 256 символов молча теряется при
  `context_for_order()` и в `start_purchase(target=...)` из-за `normalize_target_params`;
  нарушает «не обрезать» и «payload переживает рестарт». Ожидалось: восстановление через
  `normalize_product_payload` для `PAYLOAD_PASSTHROUGH_PRODUCTS`.

**Неблокирующие**

- **N1** — описание параметра `billing.image_pack_price_xtr` утверждает «Заводское значение 25»,
  фактическое заводское состояние — NULL → «Бесплатно»; тест-комментарий повторяет эту ошибку.
  Нужно согласовать текст с §1 owner-input (NULL = free) либо явно засидить 25, если это
  коммерческое требование.
- **N2** — нет reconciliation зависших `reserved` после падения/ошибки commit (см. §6).
- **N3** — int-значения в `_PG_ONLY_BOOL_DEFAULTS` (`billing.image_paid_pack_size`,
  `limits.image_free_per_user_per_chat_daily`) не применяются: ветка `_synthetic_group_items`
  синтезирует только bool, для int отдаёт `None`. Эффективные значения (3/1) работают через
  runtime-fallback, но `/api/config` покажет «не задано».
- **N4** — хука `revoke_order_credits` в refund-worker нет (готов, но не подключён). Пока цена
  NULL/free — риска нет; **до установки ненулевой цены пакета** хук обязан быть в сборке,
  иначе полный Stars-возврат оставит кредиты пользователю (XTR-37/38).
- **N5** — `web/api/shop.py` не учитывает admin-bypass и сохраняет мёртвую ветку `price_missing`
  (UI-lane).
- **N6** — отсутствие отдельного теста «covers/initiative/Vision не расходуют кредиты»
  (структурно изолировано, но XTR-28 не закреплён тестом).
- **N7** — `test_action_grants` `==` → `>=` для latest version: приемлемо, но ослабление
  зафиксировано.

## 10. Что не проверялось

- Реальный Telegram/Stars invoice, платёж, возврат, Mini App, живой `/shop` в «Тестовой»:
  в кандидате нет реальных платежей, цена по умолчанию free. Для release preparation это
  допустимо, но после деплоя нужен живой E2E бесплатного пакета (агенты, не владелец).
- Полный широкий набор «564/13» не перепрогонялся целиком (иной список файлов); вместо этого
  выполнено адресное сравнение с базой на затронутых каталожных файлах, где и найдены B2.
- UI-визуал (Playwright/Browser Use) — не применим: `web/` не изменён.

## 11. Итог

Архитектурно кандидат целостен: единая семантика цены, настоящий free-контур через grants →
`task_jobs` → worker, серверный admin-bypass, аддитивная v56 и корректный атомарный ledger.
Но основной пользовательский сценарий «квота кончилась → купи пакет» (B1) сломан, набор
каталога оставлен красным с неверной классификацией (B2), а заявленная сохранность payload
не выполняется для длинного текста (B3). Поэтому выпуск в сборку/деплой в текущем виде
не готов: **NEEDS_FIXES**. После исправления B1–B3 повторно проверить именно impacted-контракты
(сообщение об исчерпании, каталог/фикстуры, payload > 256) и не переоткрывать остальное.

*Независимая проверка выполнена по точному кандидату `582e958f5` / `77a801c5`; правки продукта
не вносились. Evidence-коммит этого отчёта — отдельный docs-only коммит поверх кандидата.*
