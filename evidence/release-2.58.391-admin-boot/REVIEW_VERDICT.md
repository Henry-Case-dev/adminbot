# Независимое ревью P0-2 (P0-ADMIN-BOOT-2026-12-25)

Кандидат: `c77da96fcb1504278c37b0b88e5086b40494bd10`
Reviewer-сессия: `ses_d53eaaa3bffeaqAqSbGFEdxbka` (независимый Reviewer, не автор)
Дата: 2026-12-25

## Вердикт

**APPROVED (READY_TO_SHIP)**

## Подтверждено по реальному diff и исходникам

- `loadAccessCtx` больше не ожидает `/api/access/chat_links` на критическом пути: связи загружаются при открытии вкладки «Доступы» и по кнопке «Обновить» (`web/app.js:19883-19909`, `38201-38207`).
- `GET /api/access/chats` по умолчанию не обращается к Telegram: отдаёт RAM-кэш заголовков и fallback (`web/api/access.py:260-344`, `web/api/avatars.py:106-116`). Расширенные заголовки/фото вынесены в `display=1` с конкурентным ограниченным обогащением (`web/api/access.py:289-319`, таймаут 4 с, семафор 5), без блокировки boot.
- `chat_display_info` ограничен `asyncio.wait_for` (3 с), transient-ошибка/таймаут не кэшируется (`web/api/avatars.py:236-272`).
- `is_chat_admin` ограничен 4 с и остаётся fail-closed; `_both_admin` и `list_chat_links` переведены на конкурентную проверку с сохранением фильтрации прав (`services/chat_links.py:232-244`, `web/api/chat_links.py:69-76,105-134`).
- Boot-preflight `/api/me`, `/api/access/me`, `/api/access/chats` ограничен 7 с через `AbortController` и структурированные исходы (`web/app.js:58-156`). При таймауте/сетевой ошибке показывается конкретный этап и кнопка повтора; HTTP 401/403/404 обрабатываются штатно.
- `loadAccessCtx` при неуспехе возвращает `{failed, stage, message}`; shell не объявляется готовым до проверки `/api/me` + `/api/access/*`; `_markAppReady()` только после успешной проверки прав (`web/app.js:18304-18380, 19172-19240, 19696-19843`).
- Retry на месте через `retryInitData()`/`window.__adminbotBootRetry`, без бесконечного reload; повторный запуск защищён `_bootInFlight` (`web/app.js:19131-19188`). `window.location.reload()` в watchdog остался только fallback при отсутствии hook (`web/static/boot-watchdog.js:47-63`).
- Watchdog показывает конкретный `window.__adminbotBootStage` и использует mounted-retry (`boot-watchdog.js:23-44`, `114-119`).
- Ошибки вторичных запросов: `loadChatLinks` и `loadChatDisplayInfo` имеют таймаут 8 с и inline-сообщения; shell остаётся доступен (`web/app.js:19883-19957`).
- Auth/RBAC/ACL не ослаблены: `access_chats` сохраняет фильтрацию `roles_srv.access_for` и `_CHAT_ROLE_DOMAIN`, `display=1` обогащает только уже видимые чаты; `list_chat_links` fail-closed; публичных тестовых обходов и секретов в URL/логах/HTML нет. Изменения `tests/test_asap7_chat_lifecycle.py` и `tests/js/evol_glass_seam_test.js` соответствуют контракту и не ослабляют проверки.

## Фактические проверки (независимый исполнитель, выводы проверены Reviewer)

- `pytest tests/test_p0_admin_boot_resilience.py` → 6 passed, EXIT=0
- `pytest tests/test_p0_admin_boot_ui.py -rs` → 6 passed, EXIT=0 (реальный Chromium, 1280×900 и 390×844)
- `pytest tests/test_asap7_chat_lifecycle.py` → 22 passed, EXIT=0
- `pytest tests/test_chat_links_ui_e2e.py` → 4 passed, EXIT=0
- `pytest tests/test_webapp_api.py -k "access_chats or chats"` → 2 passed, EXIT=0
- `pytest tests/test_audit_combined_round1_fixes_2026_12_23.py -k "link or chats or access"` → 6 passed, EXIT=0
- Node: `p0_admin_boot_resilience_test.js` → `P0-ADMIN-BOOT-RESILIENCE-OK`; `evol_glass_seam_test.js` → `EVOL-GLASS-SEAM-OK`; 15 смежных JS-тестов EXIT=0.
- `admin_ui_r2_live_fix_03_test.js` → EXIT=1 по stale-assertion; подтверждено побайтовое совпадение с base и тот же fail на base — pre-existing, не регрессия P0-2.
- `checks/run_ui_checks.py` → 11/11 PASS: normal 1440/1280/390/320, зависание `/api/access/chat_links`, зависание `/api/me` (retry через ~7.4 с), HTTP 500 `/api/me`, сетевой abort `/api/access/chats`, reload; нет JS-исключений, overflow и пересечений; shell остаётся `app-ready` при зависании вторичного запроса, этап сбоя назван явно, retry восстанавливает `me`/`accessChats`.
- Просмотрены реальные скриншоты desktop 1440/1280, mobile 390/320 (states normal/loading/error/recovered/scope panel): ошибки читаемы, inline, указан этап и действие; кнопка 44 px; вёрстка Neural Console сохранена. Pre-existing 320px `.scope-trigger` подтверждён на base и вне scope изменений.

## Visual-quality

Обязательный scoped-обзор выполнен и достаточен для P0-2: реальный отрисованный UI на desktop/mobile, состояния загрузки/ошибки/retry/reload, читаемость, доступные имена, отсутствие overflow/наложений. Ограничение: UI проверен на Playwright route-стабах `/api/*` и синтетическом `TMA_STUB`; реальный Telegram Android WebView, production reverse proxy и реальные внешние провайдеры не использовались — честно зафиксировано в `checks/README.md`, соответствует допустимой локальной симуляции раздела 14.

## Неблокирующие наблюдения

- `web/app.js:19220-19238`: `retryDeferred` планируется до разрешения `loadAccessCtx`; при ответе доступа >250 мс `loadChatDisplayInfo()` может увидеть пустой `accessChats` до открытия селектора; на shell/права не влияет.
- `web/api/chat_links.py:120-128`: `asyncio.gather` запускает по два `get_chat_member` на связь без ограничения параллельности; каждый вызов ограничен 4 с и fail-closed, на критический boot не влияет.
- `web/app.js:19701`: неиспользуемая локальная переменная `bootTimeoutMs`.
- `admin_ui_r2_live_fix_03_test.js` (pre-existing stale test) и 320px `.scope-trigger` (pre-existing base layout) — вне изменённого контракта P0-2.

## Ограничения

- Деплой, SSH и push не выполнялись.
- Не проверялись реальный Android Telegram Mini App, живая сеть и production reverse proxy; проверки выполнены в локальной симуляции на реальных файлах кандидата.
