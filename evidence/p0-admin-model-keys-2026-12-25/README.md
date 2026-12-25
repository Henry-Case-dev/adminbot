# P0-ADMIN-MODEL-KEYS-2026-12-25 (P0-1) — evidence

- Ветка: `p0-admin-model-keys-2026-12-25`
- Продуктовый/тестовый commit: `87ffba54e2bf89e9febbb586dfbd4550f3ea7493`
- Предыдущий кандидат: `4d7bfbe7a803de7d16a8ecbe1c90a946c79159d9`
- Предыдущий evidence tip: `a87807f77`
- База ветки: `69676d2b2`
- Evidence обновлено под кандидат `87ffba54e`; production не затрагивался, P0-2 / P0-3 вне области задачи.

## Что вошло в кандидат

- Единое маскированное поле API-ключа внутри input (`••••••••last4`), глаз только для нового ввода; убраны отдельная плашка, «Заменить», «Удалить» и дубли; отзыв ключа вынесен в отдельное подтверждаемое действие.
- Атомарное согласованное сохранение провайдера/URL/модели/ключа/роли/области через `/api/config`; серверная защита от передачи сохранённого ключа на другой хост; аудит и проверки полномочий.
- «Проверить» проверяет видимый черновик; без изменений — сохранённую конфигурацию; проверка не меняет сохранённую конфигурацию.
- `POST /api/llm/models`: список моделей для видимого черновика, поиск и выбор в UI, ручной ввод сохранён; список грузится только по кнопке.
- Единая серверная классификация ошибок провайдеров: auth / balance / quota / rate limit / model / context / config / transport / bad_url, человеческие сообщения, `Retry-After` с русскими формами секунд, безопасные техдетали без утечки секретов.
- Статусы и инвалидация по отпечатку конфигурации/черновика: «Есть изменения», «Данные устарели», «Доступна», «Работает резерв» и др.; согласованное отображение в заголовках, карточках и строках подключений.
- Адаптивная вёрстка: desktop-сетка; mobile/Mini App — одна колонка, подписи над полями, поля на всю ширину, touch-цели ~44px, без горизонтального скролла с 320px.

### Раунд 3 — исправления блокеров ревью и дополнительных замечаний

- **D1 (маска).** Любое редактирование/вставка/удаление при показанной маске целиком заменяет маску новым ключом (`beforeinput`/`paste` + fallback без сравнения префикса/суффикса). Новый ключ с тем же последним 4-символьным суффиксом (`sk-NEW-1111`, `sk-PASTE-1111`) сохраняется и отправляется провайдеру точно, без обрезки суффикса, с сохранением регистра и без символов маски. Маска/отмена/blur восстанавливают сохранённое состояние; глаз только у нового ввода; сохранённый секрет не показывается; маска никогда не уходит как ключ.
- **Ранние отказы проб.** `probe_openai` / `probe_block` / `list_models` (включая non-draft legacy-блоки) возвращают единые `error_category` и человеческий `user_message` до сетевого вызова; проверен сценарий с отозванным ключом.
- **Отпечаток/очистка секретов.** `connectionFingerprintOf` не содержит сырой `api_key` (digest + `api_key_present`, достаточность коллизий); при отмене или сохранении без переноса результата `connection:<id>` удаляется из `blockResults`/`blockTestMeta`; в reactive/saved-структурах после теста/сохранения/отмены нет сырого ключа.
- **Человеческие сетевые ошибки.** `saveBlock` / `saveConnection` / `deleteKeyItem` / `testConnectionDraft` / `saveModelTask` / `resetModelTask` / model-picker показывают сообщение админки («Не удалось связаться с админкой…») вместо `Ошибка сохранения: network`.
- **Отмена non-role форм.** Для image/vision и других non-role провайдерских форм добавлена «Отмена»; отмена сбрасывает черновики/маску, закрывает редактор и очищает устаревшие результаты черновика.
- **Доп. 1 (Vision foreign-host).** Сохранённый `models.vision_api_base_url=https://vision.example/v1` + `keys.vision_api_key=sk-vision-secret` при пустом `keys.llm_api_key` и черновике на основном хосте не передаёт vision-ключ на основной хост: `resolve_draft_route`/`resolve_route`/`api_key_for` привязаны к хосту/порту, `_vision_endpoint_is_dedicated` согласован с host/port; результат `missing_api_key` с «Укажите API-ключ для нового адреса сервера.», без сети. Добавлена Python-регрессия.
- **Доп. 2 (наследуемые draft-блоки).** `intel_history_main`, `intel_background_main`, `intel_reflection_main`, `embeddings_fallback1/2` при пустых base/model разрешают effective base/model/key по runtime-правилам (intel→main, fallback1→legacy, fallback2→fallback1) с запретом чужого хоста; новый хост без ключа → честный `missing_api_key`. Исправлен `_BLOCK_SAVED_BASE["embeddings_fallback2"]`.
- **Доп. 3 (`testModelTask`).** Сетевая ошибка использует `adminConnectionResultFragment`/`isAdminConnectionError`, категорию `admin_connection` и отдельный человеческий текст/состояние.
- **Доп. 4 (`modelTaskDraftChanged`).** Dirty определяется фактическим diff (mode, primary/reserve, legacy base/model/display_name, непустой немаркированный секрет против сохранённой задачи); `modelTaskCheck` очищается только при реальном изменении; при возврате к сохранённым значениям подтверждение отмены и сохранение отключены. `modelTaskPayload` не отправляет маску.
- **Non-blocker.** `image_generation._redact_secret` использует общий `secret_mask.redact_secret_text`; удалены дублирующие вложенные `if` в `saveBlock`/`deleteKeyItem`.

### Исправления по итогам первого ревью (D1–D9, сохранены)

- **D1.** Сервер отклоняет значение-маску (`422`) на `/api/config`, `/api/config/keys/own`, `/api/model-routing/connections`, random/vision путях; общий детектор — `services/secret_mask.py`.
- **D2.** Результат проверки переносится после сохранения только при совпадении отпечатка проверенного черновика; устаревший зелёный результат не остаётся.
- **D3.** Эхо-ключ и секрето-подобные фрагменты провайдера очищаются в `error_code` / `type` / `message` / `request_id` / `error` / snippet до ответа, логов и UI; ключ не возвращается в probe response.
- **D4.** `bad_url` классифицируется как `error_category=bad_url` / `CATEGORY_BAD_URL` с человеческим сообщением; сетевой abort браузер↔админка даёт `admin_connection` и «Нет связи с админкой».
- **D5.** Dirty/disabled Save отражают фактический diff; откат модели/ключа и очистка нового ключа снимают dirty и возвращают маску/disabled Save.
- **D6.** Backend инвалидирует health cache и runtime snapshot маршрута при сохранении `models.*`/`keys.*`; UI синхронизирует `runtimeRouting`/`statusData.llm_runtime`; статус не показывает устаревший «Работает резерв».
- **D7.** Для legacy/provider/random/generic secret-полей добавлен явный подтверждаемый контрол «Отозвать ключ» вне input; own-key/connection/image revoke сохранены; после отзыва строка показывает «Не настроено», устаревшее состояние очищается.
- **D8.** Vision draft наследует effective route/key по правилам main/vision и не отправляет ключ на чужой хост.
- **D9.** Старый ошибочный save-тост снимается при следующем успешном сохранении; inline-ошибки снимаются по freshness; русские формы секунд через `_seconds_ru`; после revoke не показывается «Данные устарели» до reload.

## Фактические проверки (кандидат `87ffba54e`)

| Проверка | Результат | Артефакт |
|---|---|---|
| Pytest целевой набор из 10 файлов (вкл. новые регрессии) | **216 passed**, 2 warnings, `EXIT:0` | `tests.json`, `logs/pytest.txt` |
| Node-контракты (все 6) | `P0-UI-OK`, `R05-UX-SCREENS-OK`, `IMAGE-KEY-OK`, `F9-SECRET-OK`, `EVOL-W12-INTERNALS-OK`, `P0V-UI-OK`, `EXIT:0` | `tests.json`, `logs/node.txt` |
| Backend/API harness против реального FastAPI + fake provider | **59 checks, 0 failures** | `backend-checks.json`, `logs/backend-checks.txt` |
| Backend доп. harness r2 (D8 Vision/и др.) | **67 checks, 0 failures** | `backend-extra.json`, `logs/backend-extra.txt` |
| Browser harness r2 extra (D1/D2/D7/image/mobile) | **36/36 PASS**, 1 OBS, `EXIT:0`; D2 UI echo PASS; D7 image revoke PASS | `ui-extra-review.json`, `logs/ui-extra.txt` |
| Browser harness (Playwright) | **76/77 PASS**, 1 FAIL — дефект ожидания harness (см. ниже) | `ui-browser-checks.json`, `logs/browser-checks.txt` |
| Доп. browser harness | **8/8 PASS**, 2 OBS | `ui-extra-checks.json`, `logs/extra-checks.txt` |
| Целевые D1/D7/D9/D6 UI checks | **6/6 PASS** | `fix-checks2.json`, `logs/fix-checks2.txt` |
| Новые browser checks (suffix rewrite/paste, image/vision cancel, saveConnection network) | **8/8 PASS** | `new-checks.json`, `logs/new-checks.txt` |
| Vision UI checks (inherited route, new host missing key, no raw secret) | **3/3 PASS** | `ui-extra-vision.json`, `logs/ui-extra-vision.txt` |
| Status page check | `EXIT:0`, «Работает резерв» и reserve-модель присутствуют | `status-page-check.json`, `logs/status-check.txt` |
| Stub Playwright UI (`tools/ui_p0_model_keys_e2e.py`) | **failures = 0**, 14 cases, `EXIT:0` | `ui-stub.json`, `logs/ui-stub.txt` |
| Реальный локальный backend UI (`p0_local_ui_e2e.py`) | **LOCAL REAL BACKEND FAILURES = 0**, `EXIT:0` | `ui-real-backend.json`, `logs/ui-real-backend.txt` |

### Проверка сообщённого D2 UI FAIL / обрезанного ui-extra лога

Проверено повторно:
- В сохранённом r2 evidence `evidence/review-source-inputs-p0-admin-model-keys-2026-12-25-r2/checks/logs/ui-extra.txt` лог полный (38 строк), `TOTAL 36 FAILURES 0 OBS 0`, строка D2 `ok`, и `ui-extra.json` содержит 36 checks / 0 failures; признаков D2 UI FAIL или обрезанного лога в сохранённых артефактах нет.
- Свежий прогон того же r2-харнесса против кандидата `87ffba54e` (`ui-extra-review.json`, `logs/ui-extra.txt`) — **36/36 PASS, 0 failures**, D2 UI echo-safe PASS, D7 image revoke PASS.
- Наблюдение D2: пользовательский ввод черновика присутствует в DOM input во время редактирования (это ожидаемое поведение ввода), а серверные ответы, технические поля, HTML ошибок и API-ответы не содержат echo-секрет; чек D2 прошёл.
- D2 UI FAIL/truncated log в текущем кандидате и в сохранённом r2 evidence не воспроизводится.

### Оговорка по browser harness

`ui-browser-checks.json` / `logs/browser-checks.txt`: из 77 проверок проходит 76. Единственный FAIL — `typing after placing caret in mask replaces mask (no tail appended)`: harness (`browser_checks.py:847`) жёстко сравнивает введённый в тесте `sk-INSIDE-1234` с ожиданием в нижнем регистре `sk-inside-1234`. Фактическое значение — точный ввод `sk-INSIDE-1234` (регистр сохранён, маска/хвост отсутствуют), что дополнительно подтверждено `fix-checks2.json` и `new-checks.json`. Регистр ключа не понижался ради прохождения harness.

### Реальный локальный UI-сценарий

`ui-real-backend.json` / `logs/ui-real-backend.txt`: FastAPI `create_app` + реальные маршруты и `web/app.js` в браузере; **внешний провайдер симулирован** контролируемым HTTP-сервером на `127.0.0.1:8891`, БД — in-memory fake PG/ConfigCache из `tests/test_webapp_api.py`. Проверены: маска сохранённого ключа без сырого значения в API/DOM; 401; 402; 429 с `Retry-After: 30`; 404 `model_not_found`; успешная проверка + список моделей + поиск + выбор + атомарное сохранение + reload; отказ смены хоста без нового ключа (422) с сохранением черновика; mobile 320px без overflow.

Оговорка по стенду: fake PG не реализует несвязанные фоновые эндпоинты (`/api/access/chat_links`, `/api/memory/embedding-change` → 503), поэтому их resource-load шум отфильтрован в console-проверке; JS exceptions (`pageerror`) собирались. Production и реальные платные API не вызывались.

## Скриншоты

- `screenshots/desktop-saved.png` — desktop, сохранённое состояние (stub UI)
- `screenshots/desktop-reserve.png` — desktop, «Работает резерв» (stub UI)
- `screenshots/mobile-320x640.png` — mobile 320px, одна колонка (stub UI)
- `screenshots/mobile-320x640-connection.png` — mobile 320px, форма подключения (stub UI)
- `screenshots/desktop-real-backend.png` — desktop на локальном реальном backend + fake-провайдер
- `screenshots/mobile-320-real-backend.png` — mobile 320px на локальном реальном backend + fake-провайдер
- `screenshots/desktop-mask-insertion.png` — desktop, ввод нового ключа в поле с маской
- `screenshots/desktop-image-cancel.png` — desktop, image-форма после отмены черновика
- `screenshots/desktop-vision-cancel.png` — desktop, vision-форма после отмены черновика
- `screenshots/desktop-d2-echo-safe.png` — desktop, D2 echo-safe результат проверки
- `screenshots/desktop-d7-revoked.png` — desktop, primary revoke
- `screenshots/desktop-d7-image-revoked.png` — desktop, image key revoke
- `screenshots/desktop-d8-vision-ui-success.png` — desktop, Vision UI inherited route success
- `screenshots/desktop-d8-vision-ui-error.png` — desktop, Vision UI new host missing_api_key
- `screenshots/desktop-error-auth.png`, `desktop-error-rate.png` — desktop, ошибки провайдера
- `screenshots/desktop-status-reserve.png` — desktop, статус с активным резервом
- `screenshots/mobile-320-d7-revoke-control.png` — mobile 320px, revoke control

## Ограничения

- Production deploy / SSH не выполнялись.
- Независимое ревью и продуктовая приёмка — за Reviewer/Orchestrator; этот каталог фиксирует инженерные проверки Builder.
- P0-2 и P0-3 вне области задачи.
- Несвязанные pre-existing baseline-падения (`test_webapp_f9_round1025`, `test_global_config_optimistic_round1025`, `test_chat_keys`, `test_p0_delta_routing`) не входили в целевой набор и не исправлялись.
- Harness `browser_checks.py:847` содержит опечатку ожидания `sk-inside-1234` вместо фактического `sk-INSIDE-1234`; это ограничение harness, не продуктовый дефект.
- `modelTaskDraftChanged`/`testModelTask` browser-состояния дополнительно покрыты Node-контрактными проверками (`p0_model_keys_ui_test.js`) и pytest; отдельный новый браузерный сценарий для них не добавлялся, кроме сетевой ошибки saveConnection.
- `ui-real-backend.json` сохранён как описание стенда реального локального прогона; актуальный результат в `logs/ui-real-backend.txt`.
