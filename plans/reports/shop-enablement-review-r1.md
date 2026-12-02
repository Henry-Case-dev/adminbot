# SHOP-ENABLEMENT-01 — независимое ревью r1

- **Кандидат:** `2e75ff1255cb8f85b7b5289e11800a586e270317` (tree `da0b9a4d387e026a462ca17249eee12e05c79ee9`), база `8649885242bb0c14ace74ef5bb09c499a94a9d35` (2.58.294), ветка `feat/shop-enablement-2026-12-03`, 22 файла `+915/−41`.
- **Вердикт:** **APPROVED_FOR_RELEASE_PREPARATION**. Блокирующих дефектов (оплата без секрета, клиентская цена, fail-open membership, утечка секрета, заказ без оплаты) не найдено. Продолжение продаж по-прежнему закрыто фактическим состоянием прода (нет `SHOP_PAYLOAD_SECRET`, не задана цена).
- **Проверка:** независимые прогоны на базе и кандидате, собственные пробники (удалены после прогона), детерминированный Playwright и независимый рендер в реальном браузере. Пины `REGISTRY` в кандидате корректны (695), но их сочетание с отдельным кандидатом пина 692 требует финального re-pin — см. §5.

## 1. Настройки и цена (реальный HTTP + hot-слой)

Собственная проба через `create_app(ConfigCache)` + `POST/GET /api/config`:

| Проверка | Результат |
|---|---|
| `GET /api/config` без настроек: `shop.products.image_generation.enabled` | `True` (дефолт через `_PG_ONLY_BOOL_DEFAULTS`) |
| `...price_xtr` / `...tiers` без настроек | `None` (MISSING, **не 0**) |
| `POST` цена `0` → каталог | `CONFIGURED / 0` (отличимо от missing), `_price_label` = «Бесплатно» |
| `POST` цена `10` → каталог | `CONFIGURED / 10` |
| повторное удаление ключа → каталог | `MISSING / None` |
| неизвестный ключ `...image_generation.unknown` | `422`, `неизвестный ключ` |
| `limits`-группа | 296 (было 293, +3), `REGISTRY` = **695**, TSV = 695 строк |
| `python tools/gen_param_registry_round1025.py --check` | `CHECK OK: реестр 695 == REGISTRY, карта полна, R17-чисто`, rc=0 |

Пробник на базе: `test_shop_enablement.py` падает уже на импорте `TelegramMembershipPort`, т.е. швы действительно новые; кратность RED подтверждена отдельно для артефактов (`695 == 692`), для meta (`'291'` больше нет, теперь `294`) и для `len(delta)`.

## 2. Prompt image_generation

- Сервер авторитетен: `TARGET_REQUIRED_PRODUCTS` + `normalize_image_target` (пол `MIN_IMAGE_PROMPT_CHARS=3`, без обрезки), `build_quote` фиксирует `terms["prompt"]`, `evaluate` даёт `TARGET_UNAVAILABLE` без prompt.
- HTTP-проба (без UI): `target` отсутствует/`{}`/`""`/`"   "`/`"ab"`/число/список → `target_required|prompt_required` либо `target_invalid|prompt_invalid`; **ни одного счёта и ни одной строки заказа**; `"abc"` → `invoice_created`.
- Base-проверка того же теста: `offer_unavailable/target_unavailable` — поведение действительно изменилось.
- UI: `textarea` c `aria-label="Запрос для генерации изображения"`, честные состояния (amber при пустом/коротком, серый при валидном), текст **не обрезается** (240 символов дошли до сервера байт-в-байт), при коротком prompt клик даёт notice и **не отправляет** checkout.

## 3. Membership (TelegramMembershipPort + RolesAccessPort)

Собственная end-to-end проба через `/api/shop/checkout` с реальным `ShopContextProvider` и `TelegramMembershipPort`:

| Сценарий (групповой `X-Chat-Id < 0`) | Факт |
|---|---|
| не участник (`status=left`) | `offer_unavailable`, `not_permitted`, счёта нет, ledger пуст, `get_chat_member(chat,user)` вызван |
| `get_chat_member` бросает (API/таймаут) | `offer_unavailable`, счёта нет |
| membership-порт отсутствует (`RolesAccessPort(None)`) | `offer_unavailable`, счёта нет |
| подтверждённый участник | `invoice_created` |
| ЛС (`chat_id == user_id > 0`) | счёт создаётся, `get_chat_member` не вызывается |
| глобальный админ (ACL) при падающем membership | `invoice_created`, membership не вызывается |

`handle_pre_checkout` повторно строит контекст через провайдер и отвечает Telegram `ok=False` при отказе — т.е. оплата перепроверяется в момент подтверждения.

Сетевой вызов: единственный новый путь — `bot.get_chat_member` (read-only Bot API). Проблема: своего таймаута у магазина нет; вызов ограничен `aiogram AiohttpSession.timeout = 60s` (дефолт проекта, `build_local_api_session` его не переопределяет), по таймауту — исключение → fail-closed. См. R1-1.

## 4. Секрет и денежные инварианты

| Инвариант | Факт |
|---|---|
| Платный checkout без секрета | `closed/secret_missing` **до** создания заказа: `orders == {}`, ledger `{}`, idempotency нет, invoice нет |
| Zero-price image без секрета | `authorized_unpaid`, `authorization_source=zero_price`, 1 заказ, счёта нет |
| Клиентская цена | поля `price_xtr/amount_xtr/list_price_xtr` в теле игнорируются: счёт на 10 ★ из каталога, `actual_price_xtr=10` |
| Defense-in-depth | после quote при `authorization_source=STARS` и отсутствии секрета draft отменяется и ответ `secret_missing` |
| Регистрация секрета | `SHOP_PAYLOAD_SECRET` в `CREDENTIAL_FIELDS`; на базе `test_diagnostic_policy::test_credential_registry_covers_every_secret_settings_field` **красный**, на кандидате зелёный (RED→GREEN) |
| Утечка | `/api/config` не содержит ключа `SHOP_PAYLOAD_SECRET` вовсе; значение не появляется в ответе; `sanitize` вычищает значение |
| `_require_secret()` | `create_invoice`/`handle_pre_checkout` бросают `PaymentConfigError`; `handle_successful_payment` при пропавшем секрете не теряет подтверждённые деньги (attention) |

Замечание: Telegram-путь `/shop buy` при отсутствии секрета создаёт draft/quote и падает на `create_invoice` (строка остаётся `cancelled`). Это поведение базы 2.58.294, кандидат его не меняет; платного заказа/списания нет.

## 5. Взаимодействие с пином 692 (не финальный)

Кандидат `feat/shop-enablement-2026-12-03` поднимает `REGISTRY` до **695**, а отдельный `fix/registry-pin-692` пинит **692** в 49 файлах (48 тестов + его собственный отчёт), причём множества файлов кандидатов **не пересекаются** (50 vs 22, пересечение 0).

Проверено на фактическом merge-tree (`git merge-tree --write-tree fix/registry-pin-692 2e75ff1255` → `efa4c2dc52cbc0f42a2c70b309175ef4332c9bf2`):

- в объединённом дереве `== 692` остаётся в **46 тестовых файлах**, всего **48 assertion-строк**: 45 `len(pc.REGISTRY) == 692` (одна с хвостовым комментарием) + `len(tsv)-1`, `len(rows)`, `len(keys)`; фактическое `REGISTRY` = 695;
- 5 файлов, которые правит кандидат (`test_cfg03_param_audit`, `test_param_catalog`, `test_budget_guardrails_round1024`, `test_unified_image_request_round1026`, `test_frontend_tab_mapping`), уже стоят на 695;
- дополнительно `tests/test_mca19_block_f_round1043.py` и `tests/test_round1025_f8_registry.py` пинят артефакты: `len(tsv)-1 == 692`, `len(rows) == 692`, `len(keys) == 692`, `"692" in meta`, `len(delta) == 291` — после кандидата это **695** и **294** (411→695);
- `test_round1025_f8_registry.py` на самом пине 692 всё равно красный в 3 тестах (`TestFrozenInvariants`: identity/counts/registry_keys) — его frozen-фикстуры (668/`registry_keys`) не обновлены и требуют 695.

**Итог:** 46 файлов останутся stale после объединения; финальный re-pin — **695** (REGISTRY, TSV-строки, meta, screen-map) и **294** для дельты 411→695; отчёт `registry-pin-bump-review-r1.md` пина 692 остаётся историческим свидетельством своего кандидата и не переписывается.

## 6. Тесты (независимые прогоны, Python 3.12, pytest 9.1.1, node v24.16)

| Набор | Кандидат | База `864988524` |
|---|---|---|
| `test_shop_core/durable/enablement/image_effect/ui_backend/union_grants/web` | **208 passed** | — |
| `test_routes_contract_barriers` | 54 passed | — |
| param set (`routes_barriers/param_catalog/cfg03/tab_mapping/budget_guardrails/unified_image`) | 9 failed / 198 passed | **те же 9 по именам** |
| `test_action_runtime_*` (6 файлов) | 174 passed | — |
| credential/diagnostics (7 файлов) | **310 passed / 3 failed** | 309 passed / **4 failed** (те же 3 + credential registry) |
| `node tests/js/shop_ui_test.js` | `SHOP-UI-OK` | — |

Предсуществующие падения (9 param/menu + 3 checkup telemetry) воспроизводятся на базе байт-в-байт по именам и к изменению не относятся. Плагин `pytest-timeout` в окружении отсутствует (`Unknown config option: timeout`) — это ограничение окружения прогона, не продукта.

## 7. UI (оба обязательных пути)

- **Playwright (детерминированный):** 1280×900 и 390×844 — `textarea` видим, `aria-label` на месте, hint в двух состояниях, `overflow=0`, короткий prompt → 0 запросов checkout, валидный → 1 запрос с ровно введённым текстом (240 символов без обрезки). Скриншоты: `%TEMP%\opencode\shop_ui_probe\shop_{desktop,mobile}_{initial,short,valid}.png`.
- **Browser Use:** CLI недоступен (`browser-use --doctor`: `[FAIL] daemon alive`, `0` активных соединений) — это честный технический пробел, а не успех. Независимый рендер выполнен в реальном браузере пользователя через расширение browse (Brave, CDP): переход по штатному маршруту `#/shop` (без программного переключения вкладки), реальные клики/ввод при 1280 и 390: короткий prompt → notice «Запрос слишком короткий: минимум 3 символа», invoice не создан; валидный → invoice-блок, текст сохранён; мобильный `overflow=0`. Скриншоты: `browse_desktop.png`, `browse_desktop_valid.png`, `browse_mobile.png` (тот же каталог).

Замечание по дизайну: при первом рендере пустой prompt сразу показывает amber-подсказку (ошибка), а кнопка покупки остаётся активной и объясняет отказ по клику. Это честно, но тон подсказки на пустом поле можно смягчить (не блокирует).

## 8. Scope

- Диффа в `migrations/`, промптах, `media/` нет; DDL не добавлялся; Stars-списаний в проверках нет.
- Единственный новый сетевой путь — `bot.get_chat_member` (read-only, без изменения состояния чата/прав), он не логирует данные чата (в лог идёт только `chat=<id>` и класс ошибки).
- `SHOP_PAYLOAD_SECRET` добавлен только в набор известных секретов и в `.env.example` (формулировка исправлена); значение нигде не эхоится.

## 9. Находки (не блокирующие)

| ID | Severity | Суть | Ожидание / факт | Влияние |
|---|---|---|---|---|
| R1-1 | low | У membership-вызова нет собственного таймаута | Ожидалось «ограничено таймаутом pre-checkout»; фактически — только `aiogram` 60 s, затем fail-closed | При недоступном Bot API запрос checkout может висеть до ~60 s; класс тот же, что у существующего `BotVotePort`. Стоит обернуть в `asyncio.wait_for` на 2–3 s |
| R1-2 | info | Отказ по membership/quote оставляет строку `cancelled` (draft создаётся до проверки) | Ожидание «нет оплаты» выполнено; строки-черновики остаются | Не деньги и не доступ; поведение базы для `quote_rejected`. Web-путь «нет секрета» теперь без строк вообще |
| R1-3 | medium (queue) | Пины 692 vs 695 | См. §5: 46 файлов, финальный re-pin 695/294 | Иначе полный прогон даёт шум; продуктовое поведение не затронуто |
| R1-4 | low | `shop.products.image_generation.tiers` открыт в `/api/config`, но любой тариф делает товар неиспортируемым (`max_duration_seconds=0` → `invalid_duration`) | Ожидание: рабочая цена — `price_xtr`; факт: таблица тарифов молча ломает продажу | Настройка-ловушка: стоит скрыть `tiers` для товара без длительности или явно документировать |
| R1-5 | info | Пустой prompt сразу amber-тоном | — | Косметика, поведение честное |

## 10. Что осталось для реальной покупки Stars (после мержа, не в этом ревью)

1. `SHOP_PAYLOAD_SECRET` ≥ 16 байт в secret store/`.env` прода + `systemctl restart admin_bot`; в логе — `[shop] durable service ready`.
2. Явная цена владельца: `POST /api/config` `shop.products.image_generation.price_xtr` (целое > 0); заводской цены у товара нет намеренно.
3. Проверить effective-state прода: `GET /api/shop/catalog` → `price_state=configured`, `availability.state=available`, `checkout.state=open` (не `partial`/`secret_missing`).
4. Проверить membership на реальном чате «Тестовая» (бот — администратор) и пройти цепочку invoice → `pre_checkout_query` → `successful_payment` → `paid` + постановка исполнения; сверить заказ/ledger/события.
5. Реальная покупка Stars — только с отдельным разрешением владельца (деньги); до него прод остаётся sales-closed, и один этот кандидат продажи не включает.
6. После выката — `python manage.py disk audit` и `disk cleanup --apply` (keep=2), проверка свободного места и сохранности настроек.

## 11. Границы ревью

Проверено: фактический кандидат и его родитель, реальный HTTP-путь `/api/config` и `/api/shop/checkout`, каталог/quote/invoice на in-memory store+ledger (внешние системы — фейки, как и в тестах проекта), membership-порты, redaction-контракт, пины/артефакты, UI в двух браузерных путях. Не проверено: реальный PostgreSQL/Telegram Bot API прода (это postdeploy-задача) и фактическая покупка Stars (нужно разрешение владельца).
