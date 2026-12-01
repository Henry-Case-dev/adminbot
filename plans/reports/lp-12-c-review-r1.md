# LP-12-C (SOCIAL-CONTROL-PLANE) — independent review r1

**Вердикт: NEEDS_FIXES** (продуктовое поведение и UI в порядке; блокирует новый красный хвост пяти пинов `REASON_CODES` после аддитивных кодов LP-12-C).
Кандидат: `9d9b29820b3c11331686af009b6d46e88feeaf80` (tree `b7b063935e6c23e85e75372beeb58dbdf8691df1`).
База: `f10878d5a341ea20f909089cd5ede5ae2725b3f2` (LP-12-B + F1 corrective).
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\lp-12-c-social-control-plane-7c924247f599-3be7d340`, ветка `feat/lp-12-c-social-control-plane`.
Ревью read-only: продукт, тесты и общие планы не редактировались; worktree после проверки чист; временный base-worktree создан и удалён.

## 1. Что подтверждено независимо

1. **Состав.** Diff базы → кандидат = ровно 19 файлов, +2545/−3. Нет изменений `web/api/routes.py`, `services/direct_chat_service.py`, `services/search_aggregator.py`, `services/search_service.py`, `services/evidence_policy.py`, промптов, фактчек-канона и memory-flow; нет новых pip/JS-зависимостей, нового мастера, второго key store, второй страницы. `web/app.js` — 4 аддитивных зоны (`MODULE_TABS` строка `mod_search`, карта подписи, data-блок, `workspaceTabHasContent`, методы секции) внутри существующего раздела «Поиск». `services/mca_events.py` — только +3 reason-кода (`:446-447`); `services/tool_router.py` — только вызов эмиттера (`:2603-2604`) и board-гейт (`:4493-4502`).
2. **API/RBAC.** 4 маршрута реально регистрируются через `create_app` (`web/app.py:313-318`), отдельный файл-зона `web/api/social_sources.py`. Глобальный админ — канонический `_require_global_admin` (`:104,128,160,178`); чат-скоуп — `roles.access_for` + `access.can_access_chat` (`:78-87`); все модели `extra="forbid"` (`:63,73`); повтор пробы чаще 5 с — 429 (`:41,133-140`); секреты не читаются/не возвращаются; проба для известной площадки всегда 200, даже при сбое (`:141-150`). Собственная проверка канонического ACL: глобальный админ → чужой положительный DM отклоняется (`can_access_chat == False`), свой DM и группа — разрешены.
3. **Проба.** Реальные публичные операции dvach через `DvachAdapter`/`SafeFetcher`: каталог → обзор → чтение (`services/social_sources/control_plane.py:238-293`), каждая операция ограничена `PROBE_BOARDS_TIMEOUT=20` / `PROBE_BROWSE_TIMEOUT=25` / `PROBE_READ_TIMEOUT=30` (`:33-35`), `search`/`archive` — честный `unsupported` без сети (`:294-297`). Shell/subprocess отсутствуют. `record_outcome` в пробе не вызывается — сбой не создаёт cooldown/disablement (тест `test_probe_attempts_public_ops_and_does_not_disable`, `test_probe_failure_is_honest_and_keeps_state`).
4. **Доски.** Живой каталог (`board_catalog`, кэш свежести), пустой список = без ограничения, сохранение только после валидации формы/членства; невалидный набор → 422 без записи, недоступный/пустой каталог → 503 без записи (`services/social_sources/boards.py`, `control_plane.py:386-420`, `web/api/social_sources.py:180-201`). Прежнее сохранённое значение не перезаписывается; доска вне allowlist в инструменте — типизированный `unsupported/board_not_allowed` без сети (`services/tool_router.py:4497-4502`).
5. **Наблюдаемость.** Ровно один существующий путь `mca_events` (event `social_source_outcome`, component `social_sources`, `trace_id` = `ctx.correlation_id`, только коды/числа/имена операций; `services/tool_router.py:2606-2632`). Второго журнала и чатового дампа нет; исходы читаются существующим `query_events(component="social_sources")` (`control_plane.py:423-443`). В «Что бот видел» вызов уже виден через существующий `context.tools`; новой схемы инспектора нет.
6. **UI.** Аддитивная вкладка `social` внутри `mod_search` (`web/app.js:948`), подпись «Социальные источники» (`:1016`); карточка секции (`web/index.html:2325-2555`) под двойным guard `workspaceModule.id === 'mod_search' && workspaceTab === 'social'`; вкладка появляется только у глобального админа (`web/app.js:30086-30093`) через существующий `workspaceTabs`/`workspaceTabHasContent`. Отдельной страницы/мастера нет; deep-link `#/modules/search/social` работает. Состояния `ready`/`off`/`failing` и `unsupported`-площадки рендерятся честными подписями; «Проверить» показывает реальные операции, а не «ключ сохранён = работает». Кнопки обновления/проверки/сохранения и переключение вкладок работают.
7. **Пин 648→650.** Обоснован: база уже содержит оба флага LP-12-B (`git show f10878d5:services/param_catalog.py` → `flags.social_sources_enabled`, `flags.social_source_dvach_enabled`), текущий REGISTRY = 676, `categorized` = 650; LP-12-C каталог не меняет. Ослаблений теста нет, только обновлённый комментарий и число.

## 2. Блокирующее замечание

### F1. Пять канонических пинов `len(mca_events.REASON_CODES)` не обновлены: 5 новых падений вне заявленного набора

Кандидат аддитивно добавляет 3 кода (`no_native_search`, `no_native_archive`, `board_not_allowed`) → `REASON_CODES` 357 → 360. Пять существующих файлов пиннят 357 и теперь красные. Измерено: набор из 5 файлов на кандидате — **12 failed / 70 passed**; на базе `f10878d5a` тот же набор — **7 failed / 75 passed**. Разница — ровно 5 новых падений, все из-за +3 кодов (продуктовое поведение корректно, правка только тестовая).

| Файл:строка | Ожидается в тесте | Факт |
|---|---|---|
| `tests/test_mca19_block_f_round1043.py:212` | `len(REASON_CODES) == 357` | `360` |
| `tests/test_mca20_integration_round1045.py:345` | `len(REASON_CODES) == 357` | `360` |
| `tests/test_mca10b_random_applications_block_a_round1041.py:293` | `len(REASON_CODES) == 357` | `360` |
| `tests/test_mca17c_invariants_round1047.py:53` | `len(REASON_CODES) == 357` | `360` |
| `tests/test_mca20_rework1_f1_f2.py:387` | `len(REASON_CODES) == 357` | `360` |

Impact: release-кандидат оставляет общий тест-сьют красным; заявление Builder «mca13 27 passed» верно, но выбрана не та mca-выборка — именно эти пять пинов и есть затронутые аддитивными кодами тесты. Требуемая правка: обновить 5 пинов до 360 с комментарием о трёх кодах LP-12-C (без `skip`/`xfail` и без изменения продуктового кода). После этого повторно прогнать эти 5 файлов (ожидается 75 passed / 0 failed, с учётом 7 предсуществующих падений ниже) и mca13.

Предсуществующие падения, воспроизведённые на базе (не блокеры LP-12-C, не чинить в этом слайсе):
`test_mca19::test_js_mirrors_mod_vision`; `test_mca20::test_analyst_and_verbalizer_get_same_envelope`, `test_age_is_not_falsehood_contextual`, `test_record_and_read_roundtrip`; `test_mca20_rework::test_validator_between_analyst_and_verbalizer`, `test_evidence_injection_stays_data_not_instructions`, `test_validator_correction_passes_server_guard`.

## 3. Независимая визуальная проверка (Browser Use, реальный Brave)

Запущен реальный харнесс `tools/ui_lp12c_social_control_plane.py`: `ok=true`, `failures=[]`, `console_errors=[]`, 6 скриншотов (desktop 1280×900, mobile 390×844). Для независимого Browser Use те же `web/index.html` + `app.js` + те же функции-заглушки харнесса (`ui_round1025_matrix._Handler`, `ui_lp12c_social_control_plane._api_stub`) подняты на временном порту; API-ответы — детерминированные fixtures, рендер — реальный.

Наблюдения:
- `ready`: 8 карточек, Двач «готово», остальные «не поддерживается»; операции «обзор доступно / чтение доступно / поиск нет нативного поиска / архив нет архива»; «Проверить» реально рендерит результат (каталог 158, обзор 30, чтение 12, search/archive unsupported); исходы `social_source_outcome` читаются из `mca_events`.
- `off`: «Итог: выключено · мастер поиска включён · секция выключена», Двач «выключено», операции `disabled`, секция снята; блок исходов отсутствует; ложного «работает» нет.
- `failing`: Двач «временно недоступно», обзор/чтение «временно недоступно», исход `social_source_outcome ошибка · provider_unavailable · 30012 ms`; подпись «сбой проверки не отключает источник».
- `unsupported`-площадки (X/Reddit/HN/YouTube/LinkedIn/Instagram/App Store) честно «не поддерживается» и «адаптера нет»; кнопки/ссылки не ведут в фейковый успех.
- Интеракции: клик «Проверить» → результат; снятие `/b/` + «Сохранить доски» → toast «Разрешённые доски сохранены» (stub не персистит, поэтому сводка возвращается к 2 из 4 — ограничение stub, не продукта); переключение «Обзор» ↔ «Социальные источники» меняет hash и скрывает/показывает карточку; console errors — 0.
- Layout: desktop `scrollWidth=1265 ≤ innerWidth=1280`; mobile `scrollWidth=390 == innerWidth=390`, карточки 325 px, tab-strip скроллится внутренне (существующее поведение); переполнений/наложений нет; подписи читаемы, чекбоксы имеют текстовые label, у кнопок обновления есть `aria-label`.

Скриншоты (Browser Use, вне репозитория):
`C:\Users\main\.config\opencode\WorkspaceData\temp\intelligence\adminbot-ccef72c25768\tmp\opencode\lp-12-c-review-r1\lp12c-review-ready-desktop.png`
`...\lp12c-review-off-desktop.png`
`...\lp12c-review-failing-desktop-viewport.png`
`...\lp12c-review-ready-mobile-top.png`
`...\lp12c-review-failing-mobile-viewport.png`

## 4. Неблокирующие замечания

1. **Внутренний ключ виден в `GET /api/config`.** `social.dvach_allowed_boards` не входит в `_INTERNAL_CONFIG_KEYS`/prefixes (`web/api/routes.py:670-676`), поэтому после первого сохранения попадает в `items` любой аутентифицированной роли как `category="social"`, `type="str"`, `value={boards:[...]}`. Запись через `POST /api/config` невозможна (неизвестный ключ → 422, `routes.py:1279-1281`), generic-UI его не рендерит (нет tab-source), данные публичные. Тем не менее формулировка «внутренний ключ» сильнее факта; в follow-up стоит добавить ключ в `_INTERNAL_CONFIG_KEYS` (или префикс).
2. **Харнесс смешивает master/section.** `_status_stub("ready")` жёстко отдаёт `master=True`, а общий config-stub харнесса оставляет верхний мастер «Состояние неизвестно»; на скриншотах «Итог: … мастер поиска включён» соседствует с «Состояние неизвестно». Это фикстурная неточность харнесса, не продукт: реальный `control_plane_status` и верхний тумблер читают один `flags.search_enabled` через `feature_gates` (`services/social_sources/gates.py:67-84`, `services/module_registry.py:478-483`).
3. **Снятие ограничения досок требует живого каталога.** `save_boards` при `boards=[]` всё равно сначала тянет каталог и при его недоступности даёт 503 (`control_plane.py:392-399`), хотя пустой набор не требует membership-валидации. Хранимое значение при этом не меняется — это лишь availability-edge.
4. **Дублирующий редактор флагов.** Те же `flags.social_sources_enabled` / `flags.social_source_dvach_enabled` одновременно рендерятся generic-сеткой вкладки «Основные настройки» (группа `flags_social_sources` в `TAB_MOD_SEARCH`) и кастомной карточкой. Источник записи один (`saveConfigItem` → `persistItems`), второго тумблера нет, но два места редактирования одного флага могут путать.
5. **Верхняя граница пробы.** Худший случай ~75 с (20+25+30) без общего request-timeout; UI держит спиннер и блокирует повтор. Формально bounded, но для админ-панели долго.

## 5. Честные пробелы

- Реальная live-проба `2ch.su` не запускалась (ни Builder, ни ревью): все проверки — fixtures/подменные адаптеры. По плану live-проба на целевом Linux-хосте опциональна и не входит в условие приёмки; успех live-сети не заявляю.
- Полный `pytest tests` не прогонялся; прогнаны заявленные наборы + затронутые аддитивными кодами 5 mca-файлов (и те же на базе). Других пинов `REASON_CODES`/`357` в `tests/` нет (grep), но общий прогон не подтверждён.
- Browser Use работал на реальном рендере и реальных файлах `web/`, но с детерминированными API-fixtures харнесса; живые Telegram-данные/БД/ключи не использовались.
- Деплой/effective-state/SSH не проверялись (вне задачи ревью).

## 6. Команды и результаты (мои)

```
py -3 -m pytest -q tests/test_lp12c_social_control_plane.py                  # 28 passed
py -3 -m pytest -q tests/test_webapp_api.py                                  # 171 passed
py -3 -m pytest -q tests/test_lp12b_social_selection.py \
  tests/test_social_sources_dvach.py tests/test_social_sources_fetch_article.py \
  tests/test_soul1_capability_registry.py tests/test_tool_schemas.py         # 105 passed
py -3 -m pytest -q tests/test_mca13_event_contract_round1027.py              # 27 passed
py -3 -m pytest -q tests/test_mca19_block_f_round1043.py \
  tests/test_mca20_integration_round1045.py \
  tests/test_mca10b_random_applications_block_a_round1041.py \
  tests/test_mca17c_invariants_round1047.py tests/test_mca20_rework1_f1_f2.py
  # candidate: 12 failed / 70 passed; base f10878d5a: 7 failed / 75 passed → NEW=5
py -3 -m compileall -q services/social_sources web/api/social_sources.py \
  services/tool_router.py services/mca_events.py web/app.py web/api/__init__.py  # EXIT 0
node --check web/app.js                                                      # EXIT 0
git diff --check f10878d5a..9d9b29820                                         # EXIT 0
py -3 -m tests.routes_contract --check                                       # CHECK OK, EXIT 0
py -3 tools/gen_param_registry_round1025.py --check                          # 676, EXIT 0
py -3 tools/ui_lp12c_social_control_plane.py                                 # ok=true, 6 screenshots
# Browser Use: ready/off/failing × 1280x900 и 390x844; probe, save boards, tab switch; console errors 0
```

Окружение ревью: временный base-worktree на `f10878d5a` создан и удалён; временный сервер и его скрипт остановлены/удалены; worktree кандидата чист.


## 7. Повторное ревью r2 — F1 corrective

**Вердикт r2: APPROVED_FOR_RELEASE_PREPARATION.**

- Новый HEAD: `a5874553935e975c76f393679990b4037a587c32` (tree `8a7d0aff63c0bfb4c2b82629000b2c78270eb64e`); продуктовый коммит `9d9b29820b3c11331686af009b6d46e88feeaf80` не менялся.
- `git diff --name-status 9d9b29820 a58745539` = ровно 6 путей: 5 test-файлов + evidence, +38/−5 (`--numstat`: evidence 33/0, каждый тест 1/1). `git diff ... -- services web` пуст; `git ls-tree -r` по `services`/`web` — 367 записей, блобы идентичны продуктовому коммиту.
- Все 5 пинов = 360; фактический `len(mca_events.REASON_CODES)` = 360; `no_native_search`/`no_native_archive`/`board_not_allowed` присутствуют; `git grep 'REASON_CODES) == 357'` = 0; других count-пинов нет (`REASON_CODES) ==` — только эти 5×360 плюс чужой `dcs.REASON_CODES == 16`). Skip/xfail/удалений/ослаблений нет: только 5 однострочных замен.
- Прогоны: candidate 5 файлов — **7 failed / 75 passed**; base `f10878d5a` — **7 failed / 75 passed**, имена падений совпадают, **NEW=0**. LP-12-C 28 passed; mca13 27; webapp 171; focused 105; `compileall`/`node --check`/`git diff --check`/`routes_contract --check`/registry `--check` (676) — EXIT 0.
- Evidence-обновление корректно: перечислены те же 5 файлов, названы три реальных кода, отмечено, что `no_backend` в словарь не добавлялся, заявлены 7F/75P/NEW=0 — совпадает с измерением; overclaim нет.
- Продуктовые блобы не менялись, поэтому подтверждения r1 (API/RBAC, проба, доски, наблюдаемость, UI; Playwright + независимый Browser Use со скриншотами) применимы без перепривязки к новому SHA.
- Неблокирующие NB1–NB5 r1 остаются в силе и не переоткрывались.
- Честные пробелы r1 сохраняются: live-проба 2ch.su не запускалась, полный `pytest tests` не прогонялся, деплой/SSH/effective-state вне ревью.
