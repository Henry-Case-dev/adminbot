# P0-ADMIN-MODEL-KEYS-2026-12-25 (P0-1) — evidence

- Ветка: `p0-admin-model-keys-2026-12-25`
- Продуктовый commit: `4d7bfbe7a803de7d16a8ecbe1c90a946c79159d9` (исправления D1–D9)
- Предыдущий кандидат: `af46327de0101f985819537e2b005d6fdbb4e3a9`
- База ветки: `69676d2b2`
- Evidence обновлено под кандидат `4d7bfbe7a`; production не затрагивался, P0-2 / P0-3 вне области этой задачи.

## Что вошло в кандидат

- Единое маскированное поле API-ключа внутри input (`••••••••last4`), глаз только для нового ввода; убраны отдельная плашка, «Заменить», «Удалить» и дубли; отзыв ключа вынесен в отдельное подтверждаемое действие.
- Атомарное согласованное сохранение провайдера/URL/модели/ключа/роли/области через `/api/config`; серверная защита от передачи сохранённого ключа на другой хост; аудит и проверки полномочий.
- «Проверить» проверяет видимый черновик; без изменений — сохранённую конфигурацию; проверка не меняет сохранённую конфигурацию.
- `POST /api/llm/models`: список моделей для видимого черновика, поиск и выбор в UI, ручной ввод сохранён; список грузится только по кнопке.
- Единая серверная классификация ошибок провайдеров: auth / balance / quota / rate limit / model / context / config / transport / bad_url, человеческие сообщения, `Retry-After` с русскими формами секунд, безопасные техдетали без утечки секретов.
- Статусы и инвалидация по отпечатку конфигурации/черновика: «Есть изменения», «Данные устарели», «Доступна», «Работает резерв» и др.; согласованное отображение в заголовках, карточках и строках подключений.
- Адаптивная вёрстка: desktop-сетка; mobile/Mini App — одна колонка, подписи над полями, поля на всю ширину, touch-цели ~44px, без горизонтального скролла с 320px.

### Исправления по итогам ревью (D1–D9)

- **D1.** Маска сохранённого ключа не редактируется и не сохраняется как ключ. Сервер отклоняет значение-маску (`422`) на `/api/config`, `/api/config/keys/own`, `/api/model-routing/connections`, random/vision путях; общий детектор — `services/secret_mask.py`. Ввод внутри маски сохраняет точный введённый ключ с регистром (`sk-INSIDE-1234`), без «хвоста» маски.
- **D2.** Результат проверки переносится после сохранения только при совпадении отпечатка проверенного черновика; после изменения/сохранения конфигурации устаревший зелёный результат не остаётся.
- **D3.** Эхо-ключ и секрето-подобные фрагменты провайдера очищаются в `error_code` / `type` / `message` / `request_id` / `error` / snippet до ответа, логов и UI (включая `provider_routing`, `llm_probe`, `llm_client`, `list_models`). Ключ не возвращается в probe response.
- **D4.** `bad_url` классифицируется как `error_category=bad_url` / `CATEGORY_BAD_URL` с человеческим сообщением «Проверьте адрес сервера и путь API.».
- **D5.** Dirty/disabled Save отражают фактический diff; откат модели/ключа и очистка нового ключа снимают dirty и возвращают маску/disabled Save.
- **D6.** Backend инвалидирует не только health cache, но и runtime snapshot маршрута при сохранении `models.*`/`keys.*`; UI синхронизирует `runtimeRouting`/`statusData.llm_runtime`, страница статуса не показывает устаревший «Работает резерв» после смены ключа.
- **D7.** Для legacy/provider/random/generic secret-полей добавлен явный подтверждаемый контрол «Отозвать ключ» вне input; own-key/connection revoke сохранены. После отзыва строка подключения сразу показывает «Не настроено», устаревшее состояние проверки очищается.
- **D8.** Сетевой abort браузер↔админка даёт `admin_connection` и человеческое сообщение «Нет связи с админкой», отличимое от ошибки Adminbot↔провайдер.
- **D9.** Старый ошибочный save-тост снимается при следующем успешном сохранении; inline-ошибки не дублируются и снимаются по freshness; русские формы секунд через `_seconds_ru`; после revoke не показывается «Данные устарели» до reload.

## Фактические проверки (кандидат 4d7bfbe7a)

| Проверка | Результат | Артефакт |
|---|---|---|
| Pytest целевой набор из 10 файлов | **207 passed**, 2 warnings, `EXIT:0` | `tests.json`, `logs/pytest.txt` |
| Node-контракты (`p0_model_keys_ui_test.js`, `r05_ux_screens_test.js`, `round1024_image_key_test.js`, `round1025_f9_secret_field_test.js`) | `P0-UI-OK`, `R05-UX-SCREENS-OK`, `IMAGE-KEY-OK`, `F9-SECRET-OK`, `EXIT:0` | `tests.json`, `logs/node.txt` |
| Доп. Node-контракты (`evol_w12_internals_test.js`, `p0_vision_ui_test.js`) | `EVOL-W12-INTERNALS-OK`, `P0V-UI-OK`, `EXIT:0` | `tests.json`, `logs/node-extra.txt` |
| Backend/API harness против реального FastAPI + fake provider | **59 checks, 0 failures** | `logs/backend-checks.txt` |
| Browser harness (Playwright) | **76/77 PASS**, 1 FAIL — дефект ожидания самого harness (см. ниже) | `ui-browser-checks.json`, `logs/browser-checks.txt` |
| Доп. browser harness | **8 checks, 0 failures**, 2 OBS | `ui-extra-checks.json`, `logs/extra-checks.txt` |
| Status page check | `EXIT:0`, строка «Работает резерв» и reserve-модель присутствуют | `status-page-check.json`, `logs/status-check.txt` |
| Targeted D1/D7/D9/D6 UI checks | **6/6 PASS** | `fix-checks2.json`, `logs/fix-checks2.txt` |
| Stub Playwright UI (`tools/ui_p0_model_keys_e2e.py`) | **failures = 0**, 14 cases, `EXIT:0` | `ui-stub.json`, `logs/ui-stub.txt` |
| Реальный локальный backend UI (`p0_local_ui_e2e.py`) | **LOCAL REAL BACKEND FAILURES = 0**, `EXIT:0` | `ui-real-backend.json`, `logs/ui-real-backend.txt` |

### Оговорка по browser harness

`ui-browser-checks.json` / `browser.log`: из 77 проверок проходит 76. Единственный FAIL — `typing after placing caret in mask replaces mask (no tail appended)`: harness (`browser_checks.py:847`) жёстко сравнивает введённый в тесте `sk-INSIDE-1234` с ожиданием в нижнем регистре `sk-inside-1234`. Фактическое значение поля — точный ввод `sk-INSIDE-1234` (регистр сохраняется, маска/хвост отсутствуют), что отдельно подтверждено `fix-checks2.json` (D1: UI и сохранённое значение в backend — `sk-INSIDE-1234`). Регистр ключа не понижался ради прохождения harness.

### Оговорка по дополнительному browser harness

`ui-extra-checks.json`: 8/8 PASS. Поле `deleteKeyItem_referenced_in_templates: false` в OBS — статическая строка старого сценария проверки шаблонов; фактическая кнопка «Отозвать ключ» присутствует и проверена (D7, `fix-checks2.json`).

### Реальный локальный UI-сценарий

`ui-real-backend.json`: FastAPI `create_app` + реальные маршруты и `web/app.js` в браузере; **внешний провайдер симулирован** контролируемым HTTP-сервером на `127.0.0.1:8891`, БД — in-memory fake PG/ConfigCache из `tests/test_webapp_api.py`. Проверены: маска сохранённого ключа без сырого значения в API/DOM; 401; 402; 429 с `Retry-After: 30` («30 секунд»); 404 `model_not_found`; успешная проверка + список моделей + поиск + выбор + атомарное сохранение + reload; отказ смены хоста без нового ключа (422) с сохранением черновика; mobile 320px без overflow.

Ранняя попытка локального прогона на порту `127.0.0.1:8892` получила 5 FAIL из-за оставшегося stale-процесса/серверного лимита «повтор блока чаще 5 секунд»; после остановки stale-сервера выполнен чистый повторный прогон `p0_local_ui_e2e.py` с `LOCAL REAL BACKEND FAILURES = 0` (`logs/ui-real-backend.txt`).

Оговорка по стенду: fake PG не реализует несвязанные фоновые эндпоинты (`/api/access/chat_links`, `/api/memory/embedding-change` → 503), поэтому resource-load шум этих запросов отфильтрован в console-проверке; JS exceptions (`pageerror`) собирались. Production и реальные платные API не вызывались.

## Скриншоты

- `screenshots/desktop-saved.png` — desktop, сохранённое состояние (stub UI)
- `screenshots/desktop-reserve.png` — desktop, «Работает резерв» (stub UI)
- `screenshots/mobile-320x640.png` — mobile 320px, одна колонка (stub UI)
- `screenshots/mobile-320x640-connection.png` — mobile 320px, форма подключения (stub UI)
- `screenshots/desktop-mask-insertion.png` — desktop, ввод нового ключа в поле с маской (real FastAPI + fake provider)
- `screenshots/desktop-status-reserve.png` — desktop, статус с активным резервом (real FastAPI + fake provider)
- `screenshots/desktop-real-backend.png` — desktop на локальном реальном backend + fake-провайдер
- `screenshots/mobile-320-real-backend.png` — mobile 320px на локальном реальном backend + fake-провайдер

## Ограничения

- Production deploy / SSH не выполнялись.
- Независимое ревью и продуктовая приёмка — за Reviewer/Orchestrator; этот каталог фиксирует инженерные проверки Builder.
- P0-2 и P0-3 вне области задачи.
- Несвязанные pre-existing baseline-падения (`test_webapp_f9_round1025`, `test_global_config_optimistic_round1025`, `test_chat_keys`, `test_p0_delta_routing`) не входили в целевой набор и не исправлялись.
- Harness `browser_checks.py:847` содержит опечатку ожидания `sk-inside-1234` вместо фактического `sk-INSIDE-1234`; это ограничение harness, не продуктовый дефект.
