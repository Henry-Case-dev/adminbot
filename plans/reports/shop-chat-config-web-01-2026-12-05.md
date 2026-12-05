# SHOP-CHAT-CONFIG-WEB-01 — отчёт Builder

Дата: 2026-12-05 · Ветка: `feat/shop-chat-config-web-01` · База: `f82d4c56d`
Кандидат (код+тесты): `32426b31c` + follow-up `654a66caf` (explicit mode label)

## Что сделано

Объём ограничен фронтендом: `web/app.js`, `web/index.html`, frontend/UI-тесты. Серверные файлы
(`web/api/shop.py`, `services/**`) не менялись — это зона `SHOP-CHAT-CONFIG-CORE-01`.

### 1. Область чтения/записи
- Загрузка `GET /api/shop/admin/overview` и `GET /api/shop/catalog` теперь передаёт явный
  `X-Chat-Id` снимка `activeChatId` на момент начала запроса; поздний ответ отбрасывается по
  epoch и при несовпадении chat_id.
- Сохранение товара адресуется **исходному** `draft.chatId`, а не текущему заголовку.
- Шапка админки и редактор показывают область и её источник (`shopAdminScopeSourceLabel`).
- Если сервер ещё не заявил chat-scope (`settings.inheritance.catalog_scope='chat'` или
  `scope.kind='chat'`), запись из chat-области блокируется понятной ошибкой. Это защита от
  случайной глобальной записи старым CORE-less backend; глобальная запись остаётся доступной.

### 2. Явные режимы
- `shopAdminDraft.pricingMode`: `inherit | free | fixed | tiers`; legacy-payload без
  `pricing_mode` открывается в состоянии «Выберите режим» и не угадывает free/fixed.
- `fixed` — одно поле цены; `0` отклоняется с предложением выбрать `free`.
- `tiers` — только строки тарифов; фиксированная цена не рендерится (не disabled).
- Удаление последнего тарифа очищает режим (`pricingMode=''`), включает mode-picker и
  блокирует Save; старая fixed-цена не активируется.
- `inherit` показывает источник/значение; в глобальной области недоступен.
- В UI больше нет строк `NULL`, `MISSING`, `CONFIGURED`; legacy-состояния сведены к
  «Бесплатно / Цена задана / Тарифы / Ошибка конфигурации».

### 3. Редактор тарифов
- add/remove/rename, перемещение ↑/↓, стабильный `id` строки (`:key="t.id"`).
- длительность: значение + единица `минуты / часы / дни`; на сервер уходит канонический
  `duration_seconds`; нецелые/нулевые/дублирующиеся сроки отклоняются.
- цена `>= 0` (0 разрешён внутри тарифов), название ≤ 64, предпросмотр draft.
- товары без duration-механики (`tiers_supported=false` либо `default_duration_seconds<=0`)
  не получают кнопку «Тарифы».
- админ-таблица и витрина предпочитают серверные `price_label` / `storefront_price_label`;
  локальный диапазон оставлен только как переходный fallback для старого payload.

### 4. Блокировки и сохранение
- Удалён `:disabled="shopAdminDraft.tiers.length > 0"`.
- `shopAdminBusy='save'` больше не используется: `draft.saving` блокирует только Save,
  Cancel/Close всегда доступны; `finally` снимает lock.
- `api()` получил `signal` и `timeoutMs` (20 с как reliability-таймаут запроса, не продуктовый
  лимит); timeout/abort типизированы (`aborted`, `timeout`) и не выглядят как network error.
- Ошибка сохранения сохраняет draft и поля редактируемыми; есть повторное сохранение.
- Закрытие во время сохранения отменяет запрос и очищает форму — зависшего busy нет.

### 5. Гонки при смене чата
- `shopAdminEpoch` + `AbortController`: новый overview отменяет предыдущий; ответ применяется
  только при совпадении epoch и chat_id.
- `draft.chatId` входит в baseline `shopAdminDraftDirty()`.
- `setActiveChat` сначала вызывает `shopAdminEditorLeaveGuard`: dirty draft открывает
  трёхстороннее окно «Остаться / Отменить правки / Сохранить». «Сохранить» пишет в старый
  chat_id и только затем переключает область.
- `hasUnsavedEdits()` и `beforeunload` видят shop-draft.

### 6. Цена
- Frontend не вычисляет эффективную цену для отображения: используются поля серверного
  resolver (`pricing_mode`, `price_label`, `storefront_price_label`, `tiers`).
- Legacy-fallback `shopTierMinPrice` оставлен только для старого payload до CORE-01.

## Изменённые файлы

| Файл | Изменение |
|---|---|
| `web/app.js` | scope epoch/abort, draft модель, режимы, тарифы, save/leave guard, форматтеры, `api(signal,timeoutMs)` |
| `web/index.html` | mode picker, tri-state availability, tier rows с unit/id, preview, leave modal, убрано disabled-поле |
| `tests/js/shop_chat_config_web_test.js` | новый JS-контракт (mode transitions, epoch/abort, save recovery, leave, HTML) |
| `tests/js/shop_ui_test.js` | обновлены устаревшие ожидания `NULL`/shape draft под новый контракт |
| `tests/test_webapp_js_unit.py` | регистрация нового JS-теста |

## Точный ожидаемый API CORE-01

### `GET /api/shop/admin/overview` (`X-Chat-Id` — единственный селектор области)
```json
{
  "scope": {
    "kind": "global|chat", "chat_id": null, "label": "Весь бот",
    "can_edit": true, "source": "bot_settings|chat_params",
    "updated_at": "2026-12-05T...", "revision": "..."
  },
  "settings": {
    "inheritance": { "catalog_scope": "chat", "source_label": "Настройки чата" }
  },
  "products": [{
    "key": "moderation",
    "pricing_mode": "inherit|free|fixed|tiers",
    "pricing_source": "chat_action|global_action|chat_product|global_product|legacy|default_free",
    "pricing_issue": null,
    "enabled": true,
    "enabled_mode": "inherit|on|off",
    "enabled_source": "chat_action|global_action|chat_product|global_product",
    "tiers_supported": true,
    "price_xtr": 250,
    "price_label": "250–1000 ★ · 4 тарифа",
    "storefront_price_label": "от 250 ★",
    "tiers": [{"duration_seconds": 3600, "price_xtr": 250, "label": "Перевести дух"}],
    "revision": "...", "updated_at": "...",
    "image_billing": {"pack_size": 4, "free_daily": 2, "stars_enabled": true, "resume_pending": false},
    "actions": []
  }]
}
```
- `price_label` — human-readable админ-таблица: диапазон/мин · N тарифов, `fixed` → `N ★`,
  `free` → `0 ★ — бесплатно`, `inherit` → источник.
- `storefront_price_label` — `от N ★` (или `Бесплатно`); без него фронт использует
  `price_label`, затем legacy-fallback.
- `scope.kind='chat'` или `settings.inheritance.catalog_scope='chat'` разрешает запись из
  chat-области во фронте.
- `actions[]` для action-level модерации: нужен контракт (ключ действия, `pricing_mode`,
  `pricing_source`, `price_label`, `tiers`, `enabled`) — UI-подраздел действий пока не
  реализован, т.к. CORE-01 такого массива ещё не отдаёт.

### `POST /api/shop/admin/catalog/{product_key}`
```json
{
  "mode": "set|inherit",
  "enabled_mode": "inherit|on|off",
  "enabled": true,
  "pricing": {
    "mode": "free|fixed|tiers|inherit",
    "price_xtr": 250,
    "tiers": [{"duration_seconds": 3600, "price_xtr": 250, "label": "..."}]
  },
  "expected_updated_at": "2026-12-05T...",
  "expected_config_revision": "..."
}
```
Требования к CORE:
- область только из `X-Chat-Id`; тело не задаёт scope;
- авторизация: global admin для «Весь бот»; для чата — global admin или локальный
  admin/moderator с `can_edit_param` на каждый коммерческий ключ;
- `mode=inherit` удаляет локальные pricing/enabled ключи, не трогая глобальные;
- `free` — явный 0; `fixed` — `price_xtr > 0`, иначе 422; `tiers` — непустой список,
  уникальные `duration_seconds`, `tiers_supported`, иначе 422;
- канонизация `duration_seconds`, trim label ≤64;
- CAS по `expected_updated_at`/`expected_config_revision` → 409 при устаревшей ревизии;
- ответ — новый scoped effective/raw/revision/updated_at.

Переходный адаптер дополнительно отправляет legacy-поля `price_xtr` / `tiers` (текущий
backend читает только их). CORE может их игнорировать, но не должен трактовать как второй
источник цены.

### `POST /api/shop/admin/settings/voting` и `/auction`
Принимают тот же `X-Chat-Id` и ту же серверную авторизацию. Фронт уже отправляет заголовок;
отдельного клиентского chat_id в теле нет.

## RED/GREEN и проверки

- RED (до изменения): `:disabled="shopAdminDraft.tiers.length > 0"` на поле цены; save в
  `shopAdminBusy='save'` без timeout; `loadShopAdminOverview` с early-return по `loading` и без
  epoch/abort; draft без `chatId`; `NULL — бесплатно` в UI.
- GREEN:
  - `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`
    (mode transitions, remove-last-tier picker, stable tier ids, chat-scope epoch/abort,
    save 503 recovery, save-on-switch, typed timeout, leave prompt, HTML contract).
  - `node tests/js/shop_ui_test.js` → `SHOP-UI-OK` (обновлены устаревшие NULL-ожидания).
  - `node tests/js/app_methods_dup_keys_guard_test.js` → `METHODS-DUP-KEYS-OK`
    (2104 ключа, 0 duplicate-problems).
  - `py -m pytest tests/test_webapp_js_unit.py -k "shop_ui or shop_chat_config"
    tests/test_shop_web.py tests/test_shop_ui_backend.py -q` → **33 passed**.
- Известные pre-existing failures (не связаны с этим изменением; воспроизводятся на базе
  `f82d4c56d`): `tests/test_webapp_js_unit.py` — 13 fail (APP_VERSION pins,
  `_embedModelSwapGuard`, CSP/INDEX, группы моделей), `tests/test_frontend_tab_mapping.py` —
  3–4 fail (nav.sections/role=tabpanel/старые подписи). На ветке с изменением те же наборы,
  новых падений нет; новый shop-тест проходит.

## Честные пробелы / что не сделано

1. **CORE-01 ещё не реализован** (ветка `feat/shop-chat-config-core-01` на базе без коммитов).
   Текущий backend глобальный (`settings.inheritance.catalog_scope='global'`, `global_only`
   ключи, `requires_global_admin` на запись). Поэтому в chat-области редактор показывает
   предупреждение и не отправляет запись; глобальные сохранения работают через legacy-поля.
2. **Action-level подраздел модерации** не реализован: в overview пока нет `products[].actions`
   с режимами/ценами действий. Контракт зафиксирован выше; после CORE нужен отдельный
   UI-проход (или расширение этой формы).
3. **`enabled_mode`** — часть одобренной модели редактора, но в примере POST §5.1 было только
   `enabled`. Фронт отправляет `enabled_mode` и `enabled:null` для inherit; CORE должен
   принимать это поле (или трактовать `enabled:null` как наследование).
4. **`storefront_price_label`** должен появиться в `GET /api/shop/catalog`; иначе витрина
   использует legacy-расчёт минимума из серверных тарифов.
5. Живая веб-приёмка (Playwright + независимый Browser Use) не выполнялась — по плану она
   после CORE-01.

## Что проверить живой веб-приёмкой

1. «Тестовая» vs «Весь бот»: выбрать чат, открыть товар, изменить цену/тариф, сохранить;
   вернуться в «Весь бот» — локальное значение не перезаписало глобальное; и наоборот.
2. Реальный ввод с клавиатуры/IME (mobile): правка длительности и названия тарифа не теряет
   фокус/caret, `compositionend` не сбрасывает draft; Save — только явный.
3. Удалить последний тариф → появляется выбор режима, Save заблокирован, старая fixed-цена не
   активируется; выбрать free/fixed/tiers и сохранить.
4. Смена чата при dirty draft → окно «Остаться / Отменить / Сохранить»; каждый путь проверяет
   отсутствие записи не в тот чат и отсутствие зависшего busy.
5. Медленный/упавший сервер: сохранить при 503/409/timeout — draft остаётся, поля редактируемы,
   повторное сохранение проходит; закрытие во время сохранения не оставляет блокировку.
6. Поздний ответ предыдущего чата: переключить чат во время загрузки — в админке только данные
   нового чата.
7. Тарифы: диапазон в админ-таблице, «от N ★» на витрине, карточка со всеми вариантами и
   выбранным тарифом; для `task`/`image_generation` нет кнопки «Тарифы».
8. Доступ: глобальный админ и локальный админ чата; чужой chat_id в заголовке → 403, не запись.

## Метрики кандидата

- Файлов изменено: 5 (+ новый test).
- `web/app.js`: +936/−? строк в диффе; `web/index.html`: +188.
- JS-тестов: 3 запущенных набора (2 shop + duplicate guard), Python: 33 passed.
- Новых зависимостей: нет.

---

# Fix round после ревью `faf0d9d4` (NEEDS_FIXES)

Кандидат после исправлений: `3c0d515c3` (база `f82d4c56d`, предыдущий кандидат `4016576d4`).

## B1 — голосования вне области (исправлено)

- `loadShopAdminOverview` создаёт `shopAdminVotingDraft` только если область
  голосования совпадает с текущей: глобальная область — всегда; chat-область — только
  при `settings.voting.scope='chat'` и `settings.voting.chat_id === activeChatId`.
- В chat-области без CORE-поддержки редактор скрыт, вместо него явный текст
  «Параметры голосования управляются в области «Весь бот»…». KPI/статус тоже показывает
  это состояние, а не глобальные числа под видом chat-значений.
- `shopAdminSaveVoting` перед сетью проверяет `shopAdminVotingScopeAvailable`; при
  несовпадении области возвращает `false`, **не вызывает API** и пишет причину.
- Dirty voting draft входит в `hasUnsavedEdits`, `beforeunload` и `setActiveChat`:
  смена чата открывает leave-modal с target=`voting` («Остаться / Отменить / Сохранить»).
- Клиентский guard — только UX. Серверная граница остаётся за CORE: `X-Chat-Id`
  обязан проверяться `can_access_chat`/`can_edit_param`, иначе прямой API-вызов
  по-прежнему обойдёт UI.

Точный контракт CORE для голосований:
```json
"settings": {"voting": {
  "available": true,
  "scope": "global|chat",
  "chat_id": -100,
  "poll_seconds": 600,
  "quorum": 3,
  "session_ttl_seconds": 86400,
  "revision": "chat-params-revision-or-config-revision",
  "note": "..."
}}
```
- `GET /admin/overview` с `X-Chat-Id` возвращает **значения этой области** и `scope/chat_id`.
- `POST /admin/settings/voting` принимает `X-Chat-Id`, пишет `shop.votes.*` в
  `chat_params` для chat-области и в global config для «Весь бот».
- Chat-запись: `expected_updated_at` = `chat_params.updated_at`; global-запись:
  `expected_config_revision` = config revision. Оба поля не подменяют друг друга.
- Без `scope='chat'` фронт считает голосования глобальными и не даёт их сохранить из чата.

## B2 — пустая цена тарифа (исправлено)

- `shopAdminValidateDraft` отдельно проверяет сырое значение: `''`/`null` — ошибка
  «Укажите цену тарифа…», а не `Number('')=0`.
- Явный `0` остаётся допустимым бесплатным тарифом (дизайн §6); `fixed=0` по-прежнему
  отклоняется.
- `shopAdminCanonicalTiers` для пустого значения возвращает `null`, а не 0; сохранение
  при этом блокируется валидацией.
- RED: `price_xtr=''` → validation error, canonical `null`, save не вызывает API.
- GREEN: `price_xtr=0` → валидно, уходит `price_xtr: 0` только как явный выбор.

## B3 — ошибка save-on-switch (исправлено)

- `shopAdminLeavePrompt` расширен: `target`, `saving`, `error`.
- `shopAdminLeaveSave` выставляет `prompt.saving=true`, блокирует повторный Save,
  дожидается результата, при ошибке пишет `prompt.error` и оставляет draft.
- В leave-modal добавлены `data-shop-admin-leave-error`, `:disabled="...saving"` и
  текст «Сохранение…». 503/409/timeout видны внутри модалки; после retry успешное
  сохранение очищает draft и только затем переключает область.
- RED: 503/409/timeout в save-on-switch → модалка остаётся, error виден, draft цел,
  повторный клик во время запроса не отправляет второй POST.
- GREEN: retry после ошибки сохраняет и переключает.

## B4 — второй frontend-расчёт цены (исправлено)

- `shopTierMinPrice` удалён. `shopStorefrontPriceLabel` больше не считает минимум из
  сырых тарифов и не печатает вычисленное «от N ★».
- Источник — только `product.storefront_price_label` (для `inherit` допускается
  серверный `price_label`). Для `fixed` показывается серверная эффективная `price_xtr`,
  для `free` — «Бесплатно». Для `tiers` без серверной метки — нейтральное «Тарифы»;
  для legacy без метки — «—».
- RED: tier payload без `storefront_price_label` не даёт «от N ★».
- GREEN: серверный `storefront_price_label` отображается как есть.

## Contract fixes

- `POST /admin/catalog/{key}` для inherit: `mode='inherit'`, `enabled_mode`, `enabled:null`;
  `pricing` **не отправляется**, `pricing.mode='inherit'` больше не используется.
  Legacy `price_xtr/tiers` при inherit не отправляются, чтобы не воскресить старую цену.
- CAS разделён: chat-запись отправляет только `expected_updated_at`
  (`scope.updated_at`); global-запись — только `expected_config_revision`
  (`product.revision`/`config_revision`). Одно значение больше не подставляется в оба поля.
- `enabled_mode`: остаётся обязательством CORE (принимать `inherit/on/off` либо выводить
  из `enabled_source` без лишнего override).
- `products[].actions` и action-level UI модерации — по-прежнему обязательство CORE и
  отдельный WEB-проход; в этом fix-раунде не реализованы.

## Проверки fix-раунда

- `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`
  (B1 voting scope, B2 empty price, B3 503/409/timeout leave-modal, B4 no min label,
  inherit body without pricing, split CAS).
- `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.
- `node tests/js/app_methods_dup_keys_guard_test.js` → `METHODS-DUP-KEYS-OK`
  (2108 ключей, 0 duplicate-problems).
- `py -m pytest tests/test_webapp_js_unit.py -k "shop_ui or shop_chat_config"
  tests/test_shop_web.py tests/test_shop_ui_backend.py -q` → **33 passed**.
- Полный `tests/test_webapp_js_unit.py tests/test_frontend_tab_mapping.py`:
  **16 failed / 76 passed** — ровно как на базе/предыдущем кандидате (новых падений нет;
  новый shop-тест добавляет один passed).
- Playwright / Browser Use не запускались (CORE-01 отсутствует): live-only остаток
  перечислен выше и не считается выполненным.

---

# Fix round 2 после ревью `3c15ce20` (R1–R3)

Кандидат после исправлений: `c99c21731`.

## R1 — гонка leave-modal (исправлено)

- Во время `prompt.saving` кнопки «Остаться» и «Отменить правки» заблокированы и в UI
  (`:disabled="shopAdminLeavePrompt.saving"`), и в методах: они не закрывают prompt.
- `shopAdminLeaveSave` после `await` проверяет идентичность prompt
  (`this.shopAdminLeavePrompt === prompt`) и флаг `prompt.cancelled`; поздний результат
  отменённого/заменённого prompt не пишет error, не очищает чужой prompt и не вызывает
  `setActiveChat`.
- Повторный Save во время запроса остаётся no-op; успех продукта закрывает редактор сам,
  voting-save очищает prompt только при совпадении объекта.
- RED/GREEN:
  - pending Save → Stay/Discard не выполняются, второй POST не уходит, после resolve ровно
    одно переключение;
  - prompt помечен cancelled/заменён до resolve → поздний успех не переключает область.

## R2 — остатки пустой цены (исправлено)

- `shopAdminDraftSnapshot` сохраняет `price_xtr: ''` для пустого ввода, не `Number('')=0`.
- `shopAdminDraftPreviewLabel` для пустой цены тарифа показывает «— укажите цену», а не
  «бесплатно».
- Добавлен `shopAdminValidationMessage()` и inline-блок `data-shop-admin-validation`:
  причина disabled Save видна рядом с формой (включая «Укажите цену тарифа…»).
- RED/GREEN: пустая цена → validation message, preview без «бесплатно», snapshot `''`,
  Save недоступен; явный `0` по-прежнему free-тариф.

## R3 — остаток второго price path (исправлено)

- `shopStorefrontPriceLabel` больше не возвращает сырой `price_xtr` без явного режима.
- Прямая цена разрешена только для `pricing_mode='fixed'` (и `free` — «Бесплатно»);
  `inherit` без `price_label` и legacy без метки → «—», `tiers` → «Тарифы».
- RED/GREEN: `{price_xtr:25}` без mode/label → «—», `inherit` + `price_xtr` → «—»,
  `fixed` + `price_xtr` → «25 ★», `storefront_price_label` отображается как есть.

## Точный CORE-контракт (обязательства)

1. **Scoped voting**
   - `GET /api/shop/admin/overview` с `X-Chat-Id` возвращает
     `settings.voting = {available, scope:"global"|"chat", chat_id, poll_seconds, quorum,
     session_ttl_seconds, revision, note}` для выбранной области.
   - `POST /api/shop/admin/settings/voting` принимает `X-Chat-Id`; для chat пишет
     `shop.votes.*` в `chat_params`, для global — в global config.
   - CAS: chat — `expected_updated_at` = `chat_params.updated_at`;
     global — `expected_config_revision`.
   - Без `scope="chat"`/совпадающего `chat_id` CORE не должен принимать chat-запись.
2. **Серверная авторизация области**
   - `can_access_chat` + `can_edit_param` для каждого коммерческого ключа;
     `chat_id` только из `X-Chat-Id`, не из тела; чужой/недоступный чат → 403.
   - Клиентские guard'ы (`shopAdminScopeWritesAvailable`, `shopAdminVotingScopeAvailable`)
     — только UX, не граница безопасности.
3. **Catalog**
   - `enabled_mode: inherit|on|off` (или вывод из `enabled_source` без лишнего override);
   - `products[].actions` для action-level модерации и отдельный WEB-проход;
   - `storefront_price_label` в `GET /api/shop/catalog` — единственный источник «от N ★»;
     без него витрина показывает нейтральное состояние, не считает цену.
4. **CAS/enabled**: chat-запись — `expected_updated_at`; global — `expected_config_revision`;
   inherit не отправляет `pricing`/legacy price-поля.

## Проверки fix-round 2

- `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`
  (R1 pending Stay/Discard, stale prompt, R2 preview/snapshot/validation, R3 raw price).
- `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.
- `node tests/js/app_methods_dup_keys_guard_test.js` → `METHODS-DUP-KEYS-OK`
  (2109 ключей, 0 duplicate-problems).
- `py -m pytest tests/test_webapp_js_unit.py -k "shop_ui or shop_chat_config"
  tests/test_shop_web.py tests/test_shop_ui_backend.py -q` → **33 passed**.
- Full `tests/test_webapp_js_unit.py tests/test_frontend_tab_mapping.py` →
  **16 failed / 76 passed** — как на базе/кандидате, новых падений нет.
- Playwright / Browser Use не запускались (CORE-01 отсутствует): live-only остаток
  остаётся: desktop/laptop/mobile, реальный ввод/IME, add/remove/rename/move,
  remove-last-tier, save 503/409/timeout + retry, все пути leave-modal (включая
  заблокированные Stay/Discard во время save), поздний ответ, reopen, админ-диапазон,
  витрина «от N ★», карточка со всеми вариантами.

---

# Fix round 3 (r4) после ревью `8bebbc125` (R1a/R2/R3a)

Кандидат (код+тесты): `f9144b1573168ecbe45b5f6cf803656957a10177` (предыдущий `736d94ecc`, база `f82d4c56d`).

## R1a — поздний успех заменённого prompt (исправлено)

- `shopAdminOpenEditor` при открытии/замене редактора помечает существующий
  `shopAdminLeavePrompt.cancelled = true` перед очисткой, поэтому поздний успех старого
  save не проходит success-путь.
- `shopAdminSaveProduct` при успехе leave-modal save выставляет `prompt.closedBySave = true`
  только когда текущий draft — это тот же draft и текущий prompt принадлежит этому save
  (target=`product`). `shopAdminLeaveSave` принимает отсутствие prompt после await только при
  `closedBySave`; иначе (prompt заменён другим редактором) возвращается без `setActiveChat`.
- RED (pre-fix HEAD): replacement-сценарий → `setActiveChat([888])`, `cancelled=undefined`.
  GREEN: `cancelled=true`, `setActiveChat([])`, новый draft `avatar` не закрывается.
- Регрессионный тест: `pR1LeaveRace` (блок `R1a`), отдельный независимый пробник на
  pre-fix app.js подтвердил RED, на кандидате — GREEN.

## R2/R3a — invalid/empty fixed price (исправлено)

- `shopStorefrontPriceLabel`/`shopAdminPriceLabel`/`shopAdminPriceStateLabel` сначала
  обрабатывают `pricing_issue`/`price_state==='invalid'`/`price_state_raw==='invalid'`
  приоритетно над форматированием; пустая строка/`null`/нечисловая/`<=0` fixed-цена дают
  «Недоступно» (витрина) / «Ошибка конфигурации» (админка), не `0 ★`/free.
- Legacy-админ fallback без режима больше не печатает сырую `price_xtr`: «Цена задана»
  (обновлено устаревшее ожидание в `shop_ui_test.js`).
- RED (pre-fix HEAD): `{pricing_mode:'fixed', price_xtr:0}` → `0 ★` на витрине/в админке.
  GREEN: `Недоступно`/`Ошибка конфигурации`; покрыты `0`, `''`, `pricing_issue`,
  `price_state='invalid'`, отрицательная цена.

## Проверки r4

- `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`.
- `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.
- `node tests/js/app_methods_dup_keys_guard_test.js` → `METHODS-DUP-KEYS-OK`
  (2109 ключей, 0 duplicate-problems).
- `py -m pytest tests/test_webapp_js_unit.py -k "shop_ui or shop_chat_config" tests/test_shop_web.py tests/test_shop_ui_backend.py -q` → **33 passed**.
- RED-first подтверждён независимо: pre-fix app.js падает на новом тесте (`0 ★` вместо
  `Недоступно`) и на replacement-пробнике (`setActiveChat([888])`); кандидат — зелёный.

## Что не проверялось

- Playwright и независимый Browser Use по-прежнему не выполнялись: CORE-01 отсутствует,
  backend остаётся `catalog_scope='global'`, аутентифицированное chat-scope состояние
  недоступно. Живая визуальная/вводная приёмка (desktop/laptop/mobile, реальный IME,
  replacement/leave-модалка, 503/409/timeout, поздний ответ) остаётся pending до CORE.

---

# Fix round 4 (r5) после ревью `d33145d67` (R4-1)

Кандидат (код+тесты): `7b7e5cdec2652597512d4e026673552c68f4d5f6` (предыдущий `f9144b157`, база `f82d4c56d`).

## R4-1 — checkout price/CTA/blocked (исправлено)

- Вынесен единый scope-aware resolver `shopPricingResolution` (`web/app.js`), который используют
  `shopPriceLabel`, `shopTierPrice`, `shopIsFree`, `shopCanPurchase`, `shopCheckoutPriceLabel`,
  `shopCheckoutCtaLabel` и `shopCheckoutBlocked`.
- `pricing_issue`, `price_state`/`price_state_raw === 'invalid'`, пустая/нечисловая/`<= 0`
  fixed-цена и отрицательный tier → «Недоступно»; checkout CTA — «Покупка недоступна»,
  `shopCheckoutBlocked` возвращает причину. Явный `free` и явный 0-tier остаются бесплатными;
  явный `fixed > 0` — `N ★` / «Оплатить N ★».
- Legacy payload без `pricing_mode`: unset/0 остаётся free, положительный `price_xtr` больше
  не печатается (checkout «—», CTA «Покупка недоступна», checkout блокируется).
- RED на pre-fix `d33145d67`: fixed `0`/`''` → «Бесплатно»/«Запустить бесплатно»/не блокируется;
  `pricing_issue`-only → free/не блокируется; fixed `-5` → «-5 ★»/«Оплатить -5 ★»;
  legacy `25` → «25 ★»/«Оплатить 25 ★». GREEN на кандидате — «Недоступно»/
  «Покупка недоступна»/причина; legacy — «—»/«Покупка недоступна»/причина.
- Тесты: новый блок R4-1 в `tests/js/shop_chat_config_web_test.js` (fixed `0`, `''`, `-5`,
  `'abc'`, `pricing_issue`, `price_state/raw invalid`, paid fixed, free, 0-tier, legacy paid,
  legacy free). В `shop_ui_test.js` устаревшие legacy-ожидания приведены к новому контракту
  без удаления покрытия: добавлен явный `fixed` paid, сохранены free/0/legacy-free проверки.

## Проверки r5

- `node --check web/app.js` → ok.
- `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`.
- `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.
- `node tests/js/app_methods_dup_keys_guard_test.js` → `METHODS-DUP-KEYS-OK`
  (2109 ключей, 0 duplicate-problems; pre-existing dead `_prefersReducedMotion` warning).
- `py -m pytest tests/test_webapp_js_unit.py -k "shop_ui or shop_chat_config" tests/test_shop_web.py tests/test_shop_ui_backend.py -q` → **33 passed**.

## CORE obligations (не подменялись клиентом)

- `enabled_mode` в `GET /api/shop/admin/overview` (иначе web fallback `enabled || 'on'` теряет наследование).
- `tiers_supported` в product payload.
- `storefront_price_label` в `GET /api/shop/catalog` («от N ★»).
- Scoped voting: `scope`, `chat_id`, `can_access_chat`/`can_edit_param`, revision/CAS.
- `products[].actions` для action-level модерации.
- Серверная авторизация `X-Chat-Id`; клиентские guard'ы — только UX.

## Что не проверялось

- Playwright и независимый Browser Use по-прежнему pending: CORE-01 отсутствует,
  backend остаётся `catalog_scope='global'`, аутентифицированное chat-scope состояние
  недоступно. Программные node-пробники не заменяют живую UI-проверку.

---

# Fix round 5 (r6) после ревью `0617969ab` (R5-1)

Кандидат (код+тесты): `1fdfa4ee80ee7417101674ce51b60f32bbf4d430` (предыдущий `7b7e5cdec`, docs `51b76e5b7`, база `f82d4c56d`).

## R5-1 — legacy `price_label` в checkout (исправлено)

- `shopPricingResolution` в legacy-ветке (положительный `price_xtr` без `pricing_mode`) больше
  не возвращает `serverLabel` (`storefront_price_label || price_label`): только
  `{state:'unresolved', price:null, label:'—'}`. Поэтому checkout «Стоимость» = «—»,
  CTA «Покупка недоступна», `shopCheckoutBlocked` возвращает причину.
- Production-shaped payload `{price_xtr:25, price_state:'configured', price_label:'25 ★',
  price_semantics:'paid'}`: карта — «—», админка — «Цена задана», checkout — «—» (раньше «25 ★»).
  Card/admin/checkout согласованы.
- Явный `free`, явный 0-tier и явный `fixed` не затронуты; `storefront_price_label` в legacy
  checkout тоже не протекает.
- RED на `7b7e5cdec`: тест падает на `assert.notStrictEqual(checkoutLabel, '25 ★')`
  (price assertion, не TypeError). GREEN на кандидате — «—» + блокировка.
- `checkoutCtx` дополнен `shopPriceLabel`/`shopTierPrice`/`shopIsFree`, чтобы RED был чистым
  и на более старых кандидатах; добавлены проверки production-shaped legacy и
  legacy `storefront_price_label`.

## Проверки r6

- `node --check web/app.js` → ok.
- `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`.
- `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.
- `node tests/js/app_methods_dup_keys_guard_test.js` → `METHODS-DUP-KEYS-OK`
  (2109 ключей, 0 duplicate-problems; pre-existing dead `_prefersReducedMotion` warning).
- `py -m pytest tests/test_webapp_js_unit.py -k "shop_ui or shop_chat_config" tests/test_shop_web.py tests/test_shop_ui_backend.py -q` → **33 passed**.

## CORE obligations (без изменений)

- `enabled_mode`, `tiers_supported`, `storefront_price_label` в CORE-ответах.
- Scoped voting: `scope`, `chat_id`, `can_access_chat`/`can_edit_param`, revision/CAS.
- `products[].actions` для action-level модерации.
- Серверная авторизация `X-Chat-Id`; клиентские guard'ы — только UX.

## Что не проверялось

- Playwright и независимый Browser Use остаются pending: CORE-01 отсутствует,
  backend `catalog_scope='global'`, аутентифицированное chat-scope состояние недоступно.

---

# P0 owner defect: dynamic tier name + duration + price (r7)

Кандидат (код+тесты): `f064fa425bdbb020e4516b0af95ad01f690ea4af` (на базе approved r6 `1fdfa4ee8`).

## Что исправлено

- Единый view-model тарифа (`shopTiers`/`shopTierOptions`) строит строки только из
  `product.tiers`: имя, реальная длительность (minutes/hours/days) или явное «Бессрочно»,
  цена/«Бесплатно». None из четырёх owner-тарифов и никакой preset-массив не зашиты.
- Карточка товара, выбор тарифа в checkout и блок подтверждения показывают имя, срок и цену
  **вместе**; имя больше не заменяет срок. В подтверждении выбранный тариф выводится
  отдельными строками: имя, срок, цена. Список покупок также показывает имя и срок, сумма
  остаётся серверной и gated по viewer.
- `order` из payload сортирует строки; без `order` сохраняется серверный порядок.
- Поддержаны поля forward-контракта: `id`, `name` (fallback `label`), `description`,
  `duration_seconds` или `indefinite`, `price_xtr`/`free`, `available`, `enabled`, `order`,
  `inherit`. Отсутствующие поля дают нейтральные «Без названия»/«Срок не указан»/
  «Цена не указана», не free и не вычисленную цену.
- Админ-редактор: add/edit/delete/disable/reorder, name, description, минуты/часы/дни,
  indefinite, free (включая NULL/free), explicit 0, inherit. Payload содержит
  `id/name/label/description/duration_seconds/indefinite/inherit/price_xtr/free/enabled/order`.
  Старые race/lock/CAS-исправления не менялись.
- Продуктовая доступность показывается **один раз** на карточке и один раз в checkout,
  не копируется в каждую строку тарифа. `requires_vote` без явной готовности
  (`vote_ready`/`voting.available`/`availability.vote_ready`) теперь fail-safe: продукт не
  считается доступным, checkout/CTA блокируются, причина показывается одним product-level
  состоянием. При наличии server `availability` используется она.
- Checkout-снимок продукта/тарифа (`shopCheckoutProduct`, `shopCheckoutTier`) глубоко копирует
  tiers: поздний reload каталога не меняет цену в открытом окне. При наличии
  `revision`/`updated_at` checkout отправляет `expected_config_revision`/
  `expected_updated_at`/`catalog_version` и `tier_id`; 409/stale fail-closed, каталог
  перечитывается, старый заказ/цена не переиспользуются.
- Админ-запуск остаётся бесплатным, но в подтверждении отдельно видны публичные имя/срок/цена
  выбранного тарифа; админ-режим их не скрывает.

## UI contract fields

- Tier: `id`, `name` (или `label`), `description`, `duration_seconds`, `indefinite`,
  `price_xtr`, `free`, `price_label` (display-only fallback), `available`, `enabled`,
  `order`, `inherit`.
- Product: `pricing_mode`, `has_tiers`, `tiers`, `default_tier_duration`,
  `availability.state/reasons/reason_labels`, `requires_vote`, `vote_ready` (или
  `voting.available`/`availability.vote_ready`), `executor_available`,
  `revision`/`config_revision`/`updated_at`, `scope_label`, `storefront_price_label`.
- Order snapshot: `tier_name`/`tier_label`, `duration_seconds`, `indefinite`, `amount_xtr`,
  `is_free_authorization`, `can_view_amount`, viewer flags.
- Checkout request extras: `tier_id`, `expected_config_revision`, `expected_updated_at`,
  `catalog_version` (current backend ignores extras; CORE must enforce).

## Проверки

- `node --check web/app.js` → ok.
- `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`
  (1/2/3/6 tiers, same name/different durations, zero/NULL/free, indefinite, order,
  invalid/unknown, admin CRUD/reorder, order confirmation, product-level availability,
  vote fail-safe, snapshot, CAS 409/stale).
- `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.
- `node tests/js/app_methods_dup_keys_guard_test.js` → `METHODS-DUP-KEYS-OK`
  (2121 ключ, 0 duplicate-problems; pre-existing `_prefersReducedMotion` warning).
- `py -m pytest tests/test_webapp_js_unit.py -k "shop_ui or shop_chat_config" tests/test_shop_web.py tests/test_shop_ui_backend.py -q` → **33 passed**.
- Старые shop-тесты не удалены; owner-примеры (4 тарифа/250/500/750/1000) заменены
  нейтральными фикстурами там, где они были лишь server-label данными.

## CORE / live остатки

- Текущий backend `_read_tiers` понимает только `duration_seconds`/`price_xtr`/`label`
  (duration > 0, уникальные, сортировка по сроку) и игнорирует `name/description/id/order/
  enabled/available/indefinite/inherit`; `indefinite`/`inherit` сохранить нельзя до CORE.
  CORE должен принять/вернуть эти поля и не терять `name`/`order`/`enabled`.
- Vote readiness: backend сейчас отдаёт `availability.state='available'` без runtime-проверки
  голосования. Нужен явный `vote_ready`/`voting.available` (или `unavailable` reason
  `vote_unavailable`), иначе vote-товары остаются fail-closed в Mini App.
- Checkout CAS: `tier_id`/`expected_*`/`catalog_version` должен проверять CORE (409/stale),
  иначе старый каталог нельзя гарантированно отклонить на сервере.
- Ранее зафиксированные обязательства CORE без изменений: `enabled_mode`, `tiers_supported`,
  `storefront_price_label`, scoped voting (`scope/chat_id/can_access_chat/can_edit_param`),
  action-level `products[].actions`, серверная авторизация `X-Chat-Id`.
- Playwright и независимый Browser Use не выполнялись: CORE-01 отсутствует, backend
  `catalog_scope='global'`, аутентифицированное chat-scope состояние недоступно.

---

# Fix round r8 после ревью `7f56d7cd0` (R7-1/R7-2/R7-3)

Кандидат (код+тесты): `f6521b2953e9f43a0d21801f5fd5fcfc371391ba` (на базе `f064fa425`).

## R7-1 — inherit как эксклюзивное состояние (исправлено)

- `shopPricingResolution`: любой `pricing_mode === 'inherit'` и любой tier `inherit:true`
  теперь сразу возвращают `{state:'unresolved', price:null, label:'Наследует'}` —
  независимо от `price_xtr`, `free`, `indefinite`, enabled/available. Локальная цена/free
  из inherited-данных больше не печатается.
- `shopTierViewOf`/`shopTierPriceText`: inherit обнуляет локальные `free`, `indefinite`,
  `price_xtr`, `price_label` и даёт `durationLabel:'Наследует'`/`priceLabel:'Наследует'`.
- Admin: `shopAdminCanonicalTiers` для inherit всегда отправляет `inherit:true`, `free:false`,
  `price_xtr:null`, `duration_seconds:null`, `indefinite:false`. `shopAdminValidateDraft`
  блокирует inherit+free/indefinite/local price с объяснением. Новый
  `shopAdminSetTierInherit` при включении сбрасывает local free/indefinite/price; чекбоксы
  free/indefinite/duration/price disabled при inherit.
- RED на `1fdfa4ee8`: inherit+0 показывался как «Бесплатно» (actual `'Бесплатно'`,
  expected `'Наследует'`) — behavioral assertion, не TypeError.

## R7-2 — серверный order в админ-редакторе (исправлено)

- `shopAdminOpenEditor` берёт tier source в том же порядке, что `shopTiersOf`
  (по `order`), и маппит обратно в raw tiers, чтобы не сохранять синтетические имена.
- `shopAdminCanonicalTiers` сохраняет исходный `order` каждого тарифа при неизменном
  сохранении; переписывает `order` в позиции массива только после явного
  `shopAdminMoveTier` (`_orderDirty`).
- `shopAdminAddTier` назначает новый `order` после максимального существующего.
- RED: A(order:3), B(order:1), C(order:2) — pre-fix редактор A,B,C; fixed — B,C,A,
  unchanged save order `[1,2,3]`; explicit reorder — C,B,A и `[0,1,2]`. Card/checkout
  используют тот же порядок B,C,A.

## R7-3 — чистый RED для dynamic/P0 теста (исправлено)

- Behavioral inherit RED и admin order RED идут до вызова новых `shopTiers`-методов.
- Перед dynamic-блоком добавлена явная проверка `typeof methods.shopTiers === 'function'`,
  чтобы отсутствие view-model давало AssertionError, а не
  `TypeError: Cannot read properties of undefined (reading 'call')`.
- Прогон нового теста против `1fdfa4ee8` падает на assertion
  `R7-1 RED: inherit+0 не показывается как free` (actual `'Бесплатно'`), не на TypeError.

## Проверки r8

- `node --check web/app.js` → ok.
- `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`.
- `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.
- `node tests/js/app_methods_dup_keys_guard_test.js` → `METHODS-DUP-KEYS-OK`
  (2122 ключа, 0 duplicate-problems; pre-existing `_prefersReducedMotion` warning).
- `py -m pytest tests/test_webapp_js_unit.py -k "shop_ui or shop_chat_config" tests/test_shop_web.py tests/test_shop_ui_backend.py -q` → **33 passed**.

## CORE / live остатки

- Tier schema: `id`, `name`, `description`, `order`, `indefinite`, `inherit`, `free`,
  `available`, `enabled`, duration/price; текущий backend `_read_tiers` понимает только
  duration/price/label и не сохраняет остальное.
- Vote readiness: нужен `vote_ready`/`voting.available` или `vote_unavailable` reason;
  backend пока отдаёт available без runtime-проверки.
- Checkout CAS: `tier_id`/`expected_config_revision`/`expected_updated_at`/`catalog_version`
  должен проверять CORE (409/stale).
- Scoped voting (`scope/chat_id/can_access_chat/can_edit_param`), `enabled_mode`,
  `tiers_supported`, `storefront_price_label`, action-level `products[].actions`,
  серверная авторизация `X-Chat-Id`.
- Playwright и независимый Browser Use не выполнялись: CORE-01 отсутствует, backend
  `catalog_scope='global'`, аутентифицированное chat-scope состояние недоступно.

---

# Fix round r9 после ревью `c7b67642e` (R8-1)

Кандидат (код+тесты): коммит этой ветки на базе `f6521b295` (SHA в истории ветки).

## R8-1 — отсутствующий/смешанный `order` (исправлено)

- `shopAdminAddTier`: `null`/`''`/`undefined`/нечисловой `order` считается отсутствующим
  (раньше `Number(null) === 0` давал maxOrder=0 и новый тариф получал order:1). Новый
  тариф получает `max(explicit)+1`, а при полном отсутствии явных order — `d.tiers.length`;
  коллизий нет.
- `shopAdminCanonicalTiers`: три документированных случая:
  1. `_orderDirty` (явный reorder) — order = позиция массива;
  2. все тарифы имеют явный order — значения сохраняются без изменений;
  3. есть хотя бы один отсутствующий order — проход по порядку массива (порядок
     редактора/публичный), явный order сохраняется, если он больше предыдущего,
     иначе берётся `prev+1`. Так неизменённое сохранение не меняет относительный
     порядок, явные номера не теряются и дубли не появляются.
- Новые behavioral-тесты R8-1 в `tests/js/shop_chat_config_web_test.js`:
  - 3 тарифа без order + «добавить тариф»: order уникальны, публично `A,B,C,NEW`;
  - mixed `A(order:5), B(null)` неизменённое сохранение: `A(5),B(6)`, публично `A,B`;
  - mixed explicit reorder: `B,A` и публично `B,A`;
  - explicit numbered `[1,2,3]` (R7-2) остаётся зелёным.

Пробник на исправленном кандидате:

```text
all-null+NEW        canonical A(0),B(1),C(2),NEW(3)   public A,B,C,NEW
mixed A(5),B(null)  canonical A(5),B(6)               public A,B
mixed reorder       canonical B(0),A(1)               public B,A
explicit numbered   canonical B(1),C(2),A(3)
```

RED до фикса: `R8-1 RED: null/absent order не создаёт дубли order` (3 !== 4).

## Проверки r9

- `node --check web/app.js` → ok.
- `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`.
- `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.
- `node tests/js/app_methods_dup_keys_guard_test.js` → `METHODS-DUP-KEYS-OK`
  (2122 ключа, 0 duplicate-problems; pre-existing `_prefersReducedMotion` warning).
- `py -m pytest tests/test_webapp_js_unit.py -k "shop_ui or shop_chat_config" tests/test_shop_web.py tests/test_shop_ui_backend.py -q` → **33 passed**, 90 deselected.
