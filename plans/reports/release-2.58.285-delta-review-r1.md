# Release 2.58.285 — независимое delta-ревью сборки (LP-12-C)

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION.**
Блокеров нет. Сборка = одобренные артефакты LP-12-C (`9d9b29820` + corrective `a58745539`) + version-only bump + этот отчёт; продуктовые блобы байт-идентичны одобренному tip. Продуктовый вердикт не переоткрывался.

| Поле | Значение |
|---|---|
| Кандидат | `a4eaebc5e05cc149eec816d405b5efd4d9b661cb` (tree `b9c1afff384131fe38d42337c68d80b6c51a75a8`) |
| Base / production 2.58.284 | `e556100e09e9f73f97bd3873d0fba4f784bc3a75` (tree `56070ff04c51932a6a9e01dc92ac41fd6b66ef3e`) |
| Product cherry-pick | `0594d789e` (ref `9d9b29820`, parent `f10878d5a`) |
| Corrective cherry-pick | `3afd82516` (ref `a58745539`) |
| Version-only | `5096243e4` (tree `47d572792ab05bf88be65911e5353a7989fa01d6`) |
| Worktree | `...\release-2-58-285-lp12c-3a7a9cbd95ca-cf7fea24`, ветка `release/2.58.285`, чисто |
| Ревью | read-only по продукту/тестам/планам; SSH/deploy/push не выполнялись |

## 1. Состав и идентичность переноса

`git diff --name-status e556100e0 a4eaebc5e` → ровно **30 путей: 17 M + 13 A, +2685/−17**.
Арифметика: 24 уникальных продуктовых/corrective пути (19 + 6 − 1 общий `lp-12-c-candidate.md`) + 5 version-only + 1 assembly-отчёт (`plans/reports/release-2.58.285-assembly.md`) = 30. В брифе указано «12 A» — это состояние без assembly-отчёта (17+12=29); фактически в кандидате 13 A (отчёт — 13-й), что сходится с +2685/−17.

Проверено независимо:

- `git diff --binary 9d9b29820^ 9d9b29820` и `0594d789e^ 0594d789e` — **байт-идентичны**, SHA-256 `74b117bcff287d1af83156d25d887a52cfb98283ce2c5f1769d1a2d4221e20be`, 1 412 241 байт.
- `git diff --binary a58745539^ a58745539` и `3afd82516^ 3afd82516` — **байт-идентичны**, SHA-256 `0c99e18f66ec85f6f3ac1e98994babcf0fbdbda038b894fa4170d976fbd58cd4`, 7 612 байт.
- `git diff --binary 5096243e4^ 5096243e4` — SHA-256 `41e4009872f649f9d8b9111e53af9c62e5a7d15731854c2eee7c55372c477d29`, 162 725 байт (совпадает с assembly-отчётом).
- Карта «путь+blob»: все 19 продуктовых и все 6 corrective путей в кандидате равны дереву corrective `a58745539`; единственное отличие от `9d9b29820` — `lp-12-c-candidate.md` (заменён corrective-версией, как и должно быть). 24 пути не тронуты version/assembly-коммитами.
- Чистота переноса: для 7 M-путей продукта blob в base == blob в `9d9b29820^`; 12 A-путей продукта в base отсутствуют. То есть конфликтов/ручных правок при переносе не было (продуктовый патч применился к base как есть).
- В диффе нет `plans/progress_scope.json`, `plans/workflow_state.md`, `AGENTS.md`, `web/api/routes.py`, `services/search_aggregator.py`, `services/search_service.py`, `services/evidence_policy.py`, промптов, `media/`.

## 2. Версия

- Version-коммит: **5 файлов / 9 вхождений**, `--numstat` 1/1, 1/1, 3/3, 3/3, 1/1.
- `config/settings.py`: длина блоба 362 839 == base, BOM `EF BB BF` сохранён, `2.58.284`→`2.58.285` ровно 1 вхождение; тот же литерал в `plans/docs/param-registry-round1025.meta.md` (1), `tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3), `tools/ui_mod_acl_m4b3_status_e2e.py` (1).
- Runtime: `import config.settings` → `APP_VERSION = 2.58.285`.
- `git diff --check e556100e0 HEAD` из worktree кандидата = **EXIT 0**. Из канонического master-checkout та же команда даёт `config/settings.py:3618: trailing whitespace` — это CRLF-at-EOL исторического блоба `settings.py`, а в дереве кандидата есть `.gitattributes` с `* whitespace=cr-at-eol` (файл присутствует и в base, в base→candidate дифф не входит). Дефектом кандидата не является; `cr-at-eol` проверено отдельно: EXIT 0.

## 3. Тесты и оракулы

Все прогоны — из worktree кандидата, `C:\Code\Python\adminbot\.venv\Scripts\python.exe` (Python 3.12, pytest 9.1.1):

| Набор | Результат |
|---|---|
| `tests/test_lp12c_social_control_plane.py` | **28 passed** (10.22 s) |
| `tests/test_webapp_api.py` | **171 passed** (29.53 s) |
| focused: `test_lp12b_social_selection`, `test_social_sources_dvach`, `test_social_sources_fetch_article`, `test_soul1_capability_registry`, `test_tool_schemas` | **105 passed** (4.39 s) |
| `tests/test_mca13_event_contract_round1027.py` | **27 passed** (4.84 s) |
| 5 REASON_CODES-файлов на кандидате | **7 failed / 75 passed** (9.22 s) |
| те же 5 файлов на base `e556100e0` (отдельный временный worktree, удалён) | **7 failed / 75 passed** (9.37 s) |
| сравнение падений | **NEW=0**: 7 имён идентичны (js_mirrors_mod_vision; 3× mca20 integration; 3× mca20 rework validator) |

- `len(mca_events.REASON_CODES)` = **360** на кандидате; `no_native_search`/`no_native_archive`/`board_not_allowed` присутствуют; пинов `== 357` в дереве не осталось (`git grep` = 0).
- Ослаблений нет: 5 файлов corrective — однострочные замены 357→360 с комментарием; в новом тест-файле 0 `skip`/`xfail` (слово `skipped` встречается только как ожидаемый outcome), удалений тестов нет. В `test_webapp_api.py` изменение пина 648→650 — часть одобренного продуктового коммита (LP-12-B добавил 2 product-оси; LP-12-C каталог не меняет), а не «подгонка» сборки.
- Статика: `compileall` EXIT 0; `node --check web/app.js` EXIT 0; `python -m tests.routes_contract --check` → `CHECK OK` EXIT 0; `python tools/gen_param_registry_round1025.py --check` → реестр 676 == REGISTRY, EXIT 0.

## 4. Продуктовые поверхности (проверено по коду, не по prose)

- **API/RBAC.** 4 маршрута в `web/api/social_sources.py` подключаются в `create_app` (`web/app.py:313-318`), `routes.py` не меняется. На base строк `search/social` нет → коллизий нет. Все 4 требуют `get_tma_user` (без initData → 401, `web/api/deps.py`) и `_require_global_admin` (не-админ → 403); `chat_id` статуса дополнительно проходит канонический `roles.access_for` + `access.can_access_chat`. Pydantic-модели `extra="forbid"`, probe rate-limit 5 с → 429.
- **Проба.** Реальные публичные операции через `DvachAdapter`/`SafeFetcher`, каждая под `asyncio.wait_for` (20/25/30 с); неизвестная площадка → `unsupported/no_backend` без сети; невалидные `board`/`thread` не подставляются в URL (regex, иначе берётся каталожная доска) — SSRF-вектора нет. `record_outcome` в файле **не вызывается** (только в docstring): сбой пробы не создаёт cooldown/disablement.
- **Доски.** Пустой список = без ограничения (поведение LP-12-B не меняется); сохранение только после валидации по живому каталогу, неизвестная новая доска → 422 без записи, недоступный каталог → 503 без записи, ранее сохранённая доска вне каталога сохраняется. Хранилище — существующий `ConfigCache`/`bot_settings` (ключ `social.dvach_allowed_boards`), второго store/мастера нет.
- **Инструмент.** Гейт allowlist в `services/tool_router.py:4493-4502` стоит до создания fetcher: доска вне списка → `unsupported/board_not_allowed` без сети. Ровно один путь наблюдаемости — существующий `mca_events` (`social_source_outcome`, component `social_sources`, только коды/числа/имена операций).
- **UI.** Вкладка аддитивна внутри `mod_search` (`web/app.js:948`), подпись «Социальные источники», карточка в `web/index.html` под guard `module.id==='mod_search' && workspaceTab==='social'`, видимость вкладки — только `isGlobalAdminEffective/isGlobalAdmin` (`workspaceTabHasContent`). Все 4 вызова идут с `{global:true}`, различают 401/403/429/503. Удалена ровно одна строка — старый список вкладок `mod_search` (заменён новым).
- **Запрещённых изменений нет:** нет промптов, media, routing/direct-chat, evidence canon, memory flow, SearchAggregator; нет новых pip/JS-зависимостей, key store, second page, DDL/моделей.

## 5. Мои независимые проверки (сверх прогонов)

- Скрипт-проба на кандидате: таймаут-адаптер → `ok=false/unavailable`, операции `boards=error`, `browse/read=not_attempted`, `search/archive=unsupported`, без исключения и без записи исхода; `platform='x'` → `no_backend`; `board='../../etc'`/`thread='abc'` не используются как URL; `boards_from_value` схлопывает дубли/мусор; `validate_boards` отдаёт `invalid_format`; пустой allowlist разрешает всё; `outcome_fields` даёт `module_off`/`success`/`skipped` по контракту.
- Детерминированный Playwright-харнесс `tools/ui_lp12c_social_control_plane.py` на сборке: `ok=true`, `failures=[]`, `console_errors=[]`, 6 скриншотов (desktop 1280×900, mobile 390×844), состояния ready/off/failing. После прогона харнесс перезаписал 6 tracked evidence-PNG (пиксельная нестабильность рендера) и оставил `tools/_ui_lp12c_social.json`; я восстановил файлы и удалил временный JSON — worktree снова чист и равен кандидату.
- Схема: в диффе нет `services/database.py`/моделей/миграций; максимальная константа `_SCHEMA_VERSION` = 51 (v51) не менялась → миграций нет.
- `search_social_sources` уже присутствует в base 2.58.284 (`git grep` по base) → инструмент не появляется впервые этим релизом.

## 6. Deploy-risk и обязательные postdeploy-проверки (DevOps)

Риск низкий: только новые API-маршруты и вкладка UI; нет миграций, зависимостей, промптов, media; при старте нет сети/LLM (каталог/проба — только по явному запросу). Импорт нового модуля происходит при `create_app`, поэтому главный риск — ImportError/синтаксис: `compileall` и 171 webapp-тест это закрывают.

Проверить на проде после `git pull --ff-only` + `systemctl restart admin_bot`:

1. **Identity/версия:** `git -C /var/www/admin_bot rev-parse HEAD` == `a4eaebc5e…`; `/api/status`/`.deploy/release.json` показывают `2.58.285`; identity не «verified» при расхождении.
2. **Health дважды:** `/healthz` 200 до и после рестарта; `systemctl is-active admin_bot`; `journalctl -u admin_bot --since "<deploy>"` без traceback/ImportError по `social_sources`.
3. **Схема:** существующая проверка схемы/`PRAGMA user_version` == predeploy (v51), миграций не запускалось; `mca_topics`/`mca_topic_links` row counts не изменились.
4. **4 маршрута:** `GET /api/search/social` без initData → 401; с initData не-админа → 403; с админским → 200 (`platforms`, `dvach_boards`, `outcomes`); `POST /api/search/social/probe {"platform":"x"}` → 422; повтор dvach-пробы < 5 с → 429; `GET /api/search/social/boards` → 200; `PUT /api/search/social/dvach/boards` с неизвестной доской → 422 и сохранённый список не изменён.
5. **Проба/доски:** один dvach-probe → 200, операции boards/browse/read + search/archive `unsupported`; при сбое статус `unavailable`, capability/cooldown не меняются (нет `record_outcome`).
6. **Отданные ассеты:** хэши `/app.js` и `/index.html` равны блобам кандидата; в отданном `index.html` присутствует «Социальные источники»; вкладка видна только глобальному админу, у обычного пользователя запросов к `/api/search/social` нет.
7. **REASON_CODES:** `python -c "import services.mca_events as m; print(len(m.REASON_CODES))"` == 360.
8. **Нет стартовой сети/LLM:** в журнале после рестарта нет запросов каталога/пробы без действия админа.
9. **Диск:** `python manage.py disk audit`, `python manage.py disk cleanup --apply` (deploy-пул keep=2), свободное место не ниже predeploy.
10. **Rollback:** code-only `git reset --hard e556100e0` (или deploy прежнего ref) + restart; БД/схему не откатывать (не менялись); проверить версию 2.58.284 и health.

## 7. Неблокирующие замечания (не блокируют выкат)

1. **NB1 r1 сохраняется:** `social.dvach_allowed_boards` не входит в `_INTERNAL_CONFIG_KEYS` (`web/api/routes.py:670`), поэтому после первого сохранения список виден любой аутентифицированной роли через `GET /api/config` (значение публичное, запись через `/api/config` невозможна). Follow-up, не дефект релиза.
2. Худший случай пробы ~75 с (20+25+30) без общего request-timeout; UI держит спиннер. Bounded, но долго.
3. Rate-limit пробы — per-process `_PROBE_LAST`, при нескольких воркерах лимит не общий.
4. `save_boards` при пустом списке всё равно требует живой каталог (503 при недоступности) — availability-edge, хранимое значение не меняется.
5. Харнесс `tools/ui_lp12c_social_control_plane.py` перезаписывает tracked evidence-PNG при каждом прогоне (шум в рабочем дереве у проверяющих); на прод не влияет.

## 8. Честные пробелы

- Полный `pytest tests` не прогонялся (как и в ревью LP-12-C): долгие/сетевые pre-existing кейсы; прогнаны назначенные наборы + затронутые аддитивными кодами 5 файлов на кандидате и base.
- Независимый Browser Use rendered inspection в этом delta **не перезапускался**: `web/**` байт-идентичны одобренному tip (подтверждено картой блобов), поэтому доказательство r1 переиспользовано без перепривязки к SHA; детерминированный Playwright-харнесс на сборке прогнан мной (ok=true).
- Live-проба `2ch.su` не выполнялась (fixtures/подменные адаптеры); успех живой сети не заявляю.
- SSH/деплой/effective-state не проверялись — зона DevOps; 401 для каждого маршрута выведен из общего `get_tma_user` (чтение кода), а не отдельного прогона.
- Временный base-worktree `...\release-2-58-285-base-check-…` создан для сравнения падений и удалён `git worktree remove` без `--force`.

## 9. Команды (мои, ключевые)

```
git diff --name-status e556100e0 a4eaebc5e            # 30 путей, 17 M/13 A
git diff --stat e556100e0 a4eaebc5e                   # +2685/−17
git diff --binary 9d9b29820^ 9d9b29820 | sha256sum    # 74b117bc… 1 412 241 B
git diff --binary 0594d789e^ 0594d789e | sha256sum    # 74b117bc… (идентично)
git diff --binary a58745539^ a58745539 | sha256sum    # 0c99e18f… 7 612 B
git diff --binary 3afd82516^ 3afd82516 | sha256sum    # 0c99e18f… (идентично)
git diff --binary 5096243e4^ 5096243e4 | sha256sum    # 41e40098… 162 725 B
pytest -q tests/test_lp12c_social_control_plane.py     # 28 passed
pytest -q tests/test_webapp_api.py                    # 171 passed
pytest -q <focused 5 файлов>                          # 105 passed
pytest -q tests/test_mca13_event_contract_round1027.py # 27 passed
pytest -q <5 REASON_CODES файлов>  # cand 7F/75P; base 7F/75P; NEW=0
python -m compileall -q <изменённые модули>            # 0
node --check web/app.js                               # 0
python -m tests.routes_contract --check               # CHECK OK
python tools/gen_param_registry_round1025.py --check  # 676 == REGISTRY
git diff --check e556100e0 HEAD                       # 0 (worktree кандидата)
python tools/ui_lp12c_social_control_plane.py          # ok=true, 0 failures, 0 console errors
```