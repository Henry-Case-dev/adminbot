# Web-слой и Telegram Mini App

## FastAPI

`web/app.py` создаёт приложение (`create_app`), поднимает lifespan, монтирует статику и
подключает роутеры `web/api/*`:

| Префикс | Роутеры | Назначение |
|---|---|---|
| `/api` | `routes.py` | config, роли/админы, info, status, control, LLM/vision/image test, persona |
| `/api` | `gates.py` | feature gates, worker budget |
| `/api` | `analytics.py`, `analytics_viz.py` | расходы, контекст-бюджеты, Inspector, витрины |
| `/api` | `access.py` (`/api/access`) | RBAC: чаты, админы, param permissions |
| `/api` | `chat_lore.py` | лор, отношения, досье, rebuild-задачи |
| `/api` | `memory_agi.py`, `memory_overview.py`, `initiative_vitality.py` | память, сон, ностальгия, здоровье, инициатива |
| `/api` | `anticliche.py`, `cover_styles.py`, `stories.py`, `summary_test.py` | анти-клише, обложки, истории, dry-run Summary |
| `/api/oversight` | `oversight.py`, `oversight_router.py` | сводка чатов, процессы, инциденты, killswitch |

Служебные маршруты: `GET/HEAD /healthz` (публичный статус/версия), `/media/{file_id}`
(выдача медиа), `/web/`, `/static/*` (Cache-Control, версионирование `?v=`), `/` → TMA.

## Аутентификация и RBAC

`web/api/deps.py` валидирует Telegram `initData` (HMAC) и резолвит роль/чат; `permissions.py`
и `roles.py` проверяют доступ к секциям/параметрам/ключам/действиям. Неаутентифицированный
запрос → 401/403. Сервер — единственная защита: скрытая кнопка в UI не заменяет проверку.
Секреты отдаются только как `{configured,last4}`; DSN/токены не попадают в ответы/логи.

## TMA (zero-build Vue 3)

`web/index.html` + `web/app.js` + `web/static/`:
* Vue 3 подключается локально (self-host), без CDN; Tailwind собирается в
  `web/static/vendor/tailwind.css`; DOMPurify и vis-network — vendored.
* Навигация: hash-роутер, вкладки/хабы; мобильная геометрия (safe-area, fullscreen,
  нижняя панель) — `web/static/*` (glass/polygon/fullscreen/telegram-init).
* `v-html` только через DOMPurify; CSP `script-src 'self'`.
* Сохранение настроек — явное; при ошибке показывается честный статус, а не «сохранено».
  Per-chat/global scope и RBAC применяются на сервере.

## TMA ↔ бот

`services/web_runtime.py` держит runtime-ссылку на `Bot` для веб-API; `control_service.py` —
`/api/control/*` (restart/stop/start), `status_service.py` — статус/логи/uptime,
`key_history.py` — история доступности ключей. Внешние тесты/команды не должны обходить
эти проверки.

## Наблюдаемость и деградация

* `log_ring.py` — in-memory логи с маскировкой секретов; `/api/status/logs`.
* `web/api/avatars.py` — прокси аватаров Telegram с RAM-кэшем.
* Нет PG/внешнего API — витрины показывают «нет данных»/ошибку, а не нули.
* `CacheControlStaticFiles` и `?v=APP_VERSION` — корректный cache-bust без отключения кеша.

## Тесты

JS-юниты — `tests/js/*` (`node`), Python — `tests/test_web*`, `test_*api*`, `test_*tma*`,
`test_rbac*`, `test_access*`. Живой UI — Playwright + независимый Browser Use для визуальных
изменений (оба обязательны по `AGENTS.md`).

См. `plans/ARCHITECTURE.md` §9, `plans/docs/architecture/postgres-config-rbac-budgets.md`.
