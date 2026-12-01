# LP-12-C — SOCIAL-CONTROL-PLANE: admin tab, probe, observability

**Статус: реализация кандидата (не ревью, не деплой).** Ветка
`feat/lp-12-c-social-control-plane`, база
`f10878d5a341ea20f909089cd5ede5ae2725b3f2` (LP-12-B tip `e77f9b23b` +
F1 test corrective; продукт LP-12-B не менялся). Этот файл — evidence;
кандидат-коммит см. в ответе Builder / `git log -1`.

## Что сделано

| Зона | Файл | Изменение |
|---|---|---|
| Вкладка | `web/app.js`, `web/index.html` | Аддитивная вкладка «Социальные источники» внутри существующего `mod_search` (не новая страница); кастомная секция на существующих `card/badge/btn-*`, только для глобального админа. |
| Данные вкладки | `web/app.js` | `loadSocialStatus` / `loadSocialBoards` / `probeSocialPlatform` / `toggleSocialBoard` / `saveSocialBoards`; флаги пишутся штатным `saveConfigItem` (POST `/api/config`, per-chat override сохраняется); перечитывание при смене чата. |
| Effective-статус | `services/social_sources/control_plane.py` | Один read-слой над `capability_registry.resolve("social_sources")`: мастер поиска AND секция AND platform-ось, per-platform substates, chat override/ACL — канонический `feature_gates`, второго ACL нет. |
| Проба | `services/social_sources/control_plane.py`, `web/api/social_sources.py` | Реальные публичные операции dvach через `DvachAdapter`/`SafeFetcher`: каталог досок → обзор → чтение; таймауты на операцию; `search`/`archive` — честный `unsupported`. Проба **не** вызывает `record_outcome`, сбой не отключает источник. |
| Доски | `services/social_sources/boards.py` | Управляемый список разрешённых досок: формат-id + валидация по **живому** каталогу (кэш адаптера), без захардкоженной таблицы; пустой список = без ограничения; отклонение не перезаписывает сохранённое. |
| RBAC/чат | `web/api/social_sources.py` | `GET /api/search/social` (global admin + chat scope через `roles.access_for`/`access.access_chat`), `POST /api/search/social/probe` (global admin, 5 c rate-limit, always 200 для dvach), `GET /api/search/social/boards`, `PUT /api/search/social/dvach/boards` (422 при неизвестных досках, 503 без каталога). |
| Tool | `services/tool_router.py` | `search_social_sources`: доска вне allowlist → типизированный `unsupported/board_not_allowed` без сети; исход вызова → `mca_events` (component `social_sources`, event `social_source_outcome`, `trace_id` = correlation_id хода). |
| Словарь | `services/mca_events.py` | Аддитивные reason-коды `no_native_search`, `no_native_archive`, `board_not_allowed` (единый словарь, второго журнала нет). |
| Регистрация | `web/app.py`, `web/api/__init__.py` | Отдельный файл-зона роутера (прецедент stories/memory_topics); `web/api/routes.py` не менялся. |

Каталог параметров **не менялся**: REGISTRY 676, GROUPS 123,
`gen_param_registry_round1025.py --check` EXIT 0. Список досок — внутренний
ресурс control plane (`social.dvach_allowed_boards` в существующем
`bot_settings`), а не второй продуктовый тумблер и не второй key store:
включение остаётся у двух флагов LP-12-B в каталоге, редактируется только
этой панелью.

## Acceptance (scope LP-12-C)

- **1) Аддитивная вкладка — покрыто.** `WORKSPACE_TABS['mod_search']`
  содержит `social`; `#/modules/search/social` открывается (Playwright
  deep-link), tab strip `Обзор · Социальные источники · Основные настройки …`,
  новых страниц/мастеров/хранилищ ключей нет.
- **2) Проба по существующему паттерну — покрыто.** Реальные операции
  каталога/обзора/чтения через `SafeFetcher`, bounded `PROBE_*_TIMEOUT`,
  никакого shell/CLI; `search/archive` — `unsupported` без сети;
  auth/not_configured выражены честным `unsupported/no_backend` у площадок
  без адаптера. Сбой пробы не пишет `record_outcome` → нет permanent
  disablement (тест + отдельный контроль).
- **3) Доски и наследование — покрыто.** Валидация по живому каталогу,
  пустой список = все доски, сохранение с отклонением не перезаписывает
  прежнее значение; effective-статус из capability-реестра (мастер/секция/
  platform, GLOBAL→CHAT через существующий `feature_gates`).
- **4) Исходы в существующей диагностике — покрыто.** Один `mca_events`-
  журнал (event `social_source_outcome`, component `social_sources`,
  только коды/числа/имена операций), отображается в блоке «Последние
  исходы» вкладки; вызов инструмента уже виден в «Что бот видел» через
  существующий `context.tools`. Второго журнала/чатового дампа нет.
- **5) UI-состояния — покрыто.** `ready` (Двач готов, остальные
  `не поддерживается`), `off` (мастер/секция выключены → «выключено», не
  «работает»), `failing` (провайдер `временно недоступно`), unsupported
  платформы; детерминированные fixtures; скриншоты desktop (1280×900) и
  mobile (390×844) в `evidence/lp-12-c/`:
  `social-ready-desktop.png`, `social-ready-mobile.png`,
  `social-off-desktop.png`, `social-off-mobile.png`,
  `social-failing-desktop.png`, `social-failing-mobile.png`.
  Харнесс также кликает «Проверить» и сохраняет набор досок.

## Команды и результаты

```
py -3 -m pytest -q tests/test_lp12c_social_control_plane.py        # 28 passed
py -3 -m pytest -q tests/test_webapp_api.py                         # 171 passed
py -3 -m pytest -q tests/test_lp12b_social_selection.py \
  tests/test_social_sources_dvach.py tests/test_social_sources_fetch_article.py \
  tests/test_soul1_capability_registry.py tests/test_tool_schemas.py # 105 passed
py -3 -m pytest -q tests/test_mca13_event_contract_round1027.py     # 27 passed
py -3 -m compileall -q services/social_sources web/api/social_sources.py \
  services/tool_router.py services/mca_events.py web/app.py web/api/__init__.py  # EXIT 0
node --check web/app.js                                             # EXIT 0
git diff --check                                                    # EXIT 0
py -3 -m tests.routes_contract --check                              # CHECK OK, EXIT 0
py -3 tools/gen_param_registry_round1025.py --check                 # 676, EXIT 0
py -3 tools/ui_lp12c_social_control_plane.py                        # ok=true, 6 screenshots
```

## Изменённые контракты

- 2 интеграционных теста в существующем `tests/test_webapp_api.py`
  (`TestLp12cSocialControlPlane`) проверяют регистрацию маршрутов через
  `create_app` и RBAC (admin 200 / обычный пользователь 403).
- 4 новых маршрута (в отдельном роутере; `web/api/routes.py` не менялся):
  `GET /api/search/social`, `POST /api/search/social/probe`,
  `GET /api/search/social/boards`, `PUT /api/search/social/dvach/boards`.
- 1 новое имя события `mca_events`: `social_source_outcome`
  (`component=social_sources`).
- 3 аддитивных reason-кода: `no_native_search`, `no_native_archive`,
  `board_not_allowed`.
- 1 внутренний ключ `bot_settings`: `social.dvach_allowed_boards`
  (не ParamSpec; REGISTRY/каталог не меняются).
- Поведение `search_social_sources`: доска вне непустого allowlist →
  `unsupported/board_not_allowed`; пустой allowlist сохраняет поведение
  LP-12-B.

## Исправлен устаревший пин (не регрессия LP-12-C)

`tests/test_webapp_api.py::TestParamPermissionFlagsApi` пинил
`len(categorized) == 648`; фактические данные на базе уже 650 из-за двух
флагов LP-12-B. Пин обновлён до 650 с комментарием; параметров LP-12-C не
добавляет (REGISTRY остаётся 676). Это единственная правка вне нового
скоупа; она восстанавливает зелёный webapp-набор.

## Corrective F1 (LP-12-C review r1) — только тесты

Ревью `plans/reports/lp-12-c-review-r1.md` (commit `82fd10a3b`, SHA-256
`B0A188E258C69C6D66A04848D0AAA7CDBD0E46176308A4C4A34E1F2656841E5E`)
подтвердило продуктовое поведение и нашло один блокирующий дефект: пять
устаревших пинов `REASON_CODES == 357` вне заявленного набора. Аддитивные
коды LP-12-C подняли словарь 357→360; фактические имена в
`services/mca_events.py` — `no_native_search`, `no_native_archive`,
`board_not_allowed` (`no_backend` — причина substate, в словарь НЕ
добавлялась). Пины обновлены ровно до 360 с комментарием; других
`357`, привязанных к `REASON_CODES`, в `tests/` не осталось (grep = 0).

```
tests/test_mca19_block_f_round1043.py:212
tests/test_mca20_integration_round1045.py:345
tests/test_mca10b_random_applications_block_a_round1041.py:293
tests/test_mca17c_invariants_round1047.py:53
tests/test_mca20_rework1_f1_f2.py:387
```

Проверка «кандидат = база» на этих 5 файлах:

```
candidate: 7 failed, 75 passed
base f10878d5a: 7 failed, 75 passed   # те же 7 имён; NEW=0
```

Предсуществующие 7 падений (не связаны с LP-12-C): `test_js_mirrors_mod_vision`,
три `TestValidatorStage`, `test_analyst_and_verbalizer_get_same_envelope`,
`test_age_is_not_falsehood_contextual`, `test_record_and_read_roundtrip`.

Продуктовые блобы не менялись: `git diff --stat <product-commit>..HEAD -- services web` пуст. Новый F1-коммит — только 5 test-файлов и этот evidence.

## Честные ограничения

1. **Живая проба 2ch.su не запускалась** с этой машины: Playwright-харнесс
   использует детерминированные stub-ответы `SafeFetcher`-контракта, сетевых
   вызовов в тестах 0. Реальный адаптер покрыт LP-12-A fixtures; optional
   live-проба на целевом Linux-хосте остаётся за DevOps/Reviewer.
2. **Независимый Browser Use ещё впереди** — по условию задачи он пройдёт
   позже на этом же харнессе; Playwright здесь — Builder-evidence, не
   замена независимой приёмке.
3. **Список досок — внутренний `bot_settings`-ключ**, а не ParamSpec: это
   осознанно, чтобы не менять REGISTRY и не появляться вторым редактором в
   generic-сетке. Продуктовые оси включения остаются в каталоге.
4. **Per-platform детали пробы** живут во вкладке «Социальные источники»;
   «Что бот видел» показывает сам вызов `search_social_sources` через
   существующий `context.tools` (новой схемы инспектора не вводилось).
5. Семь площадок без адаптера честно `unsupported/no_backend`; ключи/
   авторизация не имитируются (owner §12.6).
