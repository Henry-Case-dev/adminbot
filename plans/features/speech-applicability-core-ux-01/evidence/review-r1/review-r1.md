# Независимое ревью r1 — SAC-S1 / SAC-CORE (speech applicability + unified personality UX)

- Дата: 2026-11-28
- Кандидат: `0f59db8e18c07a6cb2e0c43fd794a487563ed7ff` (tree `ae967522…`), ветка `feat/speech-applicability-core-ux`
- База: `886d11073` (2.58.258, release/ur-ban02-2.58.258)
- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\speech-applicability-core-ux-fb0425f048bb-6f9fc4ad`
- Источники: `plans/owner_inputs/2026-11-28-speech-applicability-personality-core-ux.md` (sha256 `eb7b078f…1ee8` — совпал с map), `plans/owner_inputs/2026-11-28-unified-personality-architecture.md` (sha256 `5132ee5a…537d` — совпал с map; приоритетнее).
- Карты: map1 `requirements-map.json` 23 items + 46 additional = 58 required (18+40) / 5+5 context / 1 duplicate; map2 `requirements-map-personality.json` 69 items = 52 required + 17 context. Значение dispatch «58/52» подтверждено.
- Builder evidence: `plans/features/speech-applicability-core-ux-01/evidence/evidence.md`, sha256 `e291ae8650622385c7b96f09a1821478d7e7ca18a8ddce2fe1bdb6b3d47ce6fa` (совпал).
- Режим: read-only по продукту/тестам/ledger. Временный стенд — стабы `/api/*` из `tests/ui_p0a_ux_speech_compact_e2e.py` (`make_api_handler`), реальные `web/index.html|app.js|app.css` кандидата.

## ВЕРДИКТ: NEEDS_FIXES

## 1. Природа дефекта речи (проверено лично)

- `web/api/routes.py::get_config`: к условию добавлено `spec.type == "float"`; группа `limits_temperature` = 3 float-ключа (`chat_temperature_{precise,balanced,chatty}`) + str-селектор `chat_temperature_preset_default` (`services/param_catalog.py:2263-2279`). Пометка `inactive` теперь только у float-значений; пресет получает `active`.
- Текст пометки: «...значение влияет только на подбор слов и не отключает инструкции личности и речи.» У самой temperature; карточка «Речь и характер» (`speechModeStatus`, `directModesView().speech.line`) temperature-причину не выводит. `configEffBadge` продолжает показывать «не применяется» у температурного ключа.
- Runtime-гейта по семейству модели нет: `provider_ignores_temperature` используется только в `routes.py` и `param_catalog.py`; `mca_vision._is_reasoning_model` влияет лишь на лимит вывода vision; `prompt_composer` гейтит Core/Identity только профилем и флагами (`character_core_enabled`, `persona_enabled`), не моделью; `direct_chat_service`/`llm_client` снимают только сам параметр temperature при несовместимости (`_INCOMPATIBLE_PARAMETERS`), текстовые слои не трогают. Новых allowlist/гейтов нет.
- Карточка: независимый node-вызов реального `speechModeStatus` — `inactive`→`active`, `no_op`/`legacy`→`inactive`, `null`→`null` (CARD-STATUS-OK).

## 2. Payload (reasoning-модель)

- Независимая сборка `prompt_composer.compose_prompt` (fixture `test_soul1_composer_layers.full_plan`): Core и Identity `rendered=True`, текст Core и «Имя: Бот» в system, речевой слой в payload; `_duplicate_character_segment` снимает дубль один раз (identity conflict `duplicate_owner_character`), сборка не ломается.
- `provider_ignores_temperature("o3-mini")=True`, `"gpt-4o"=False`; на состав промпта это не влияет (модель не вход composer).

## 3. Задвоение характера

- UI: поле «Характер» отсутствует (`charLabels=0` на 1280/390/320), замены нет; в блоке личности 1 textarea ядра + 1 textarea биографии.
- `savePersona()` не отправляет `system_prompt_overrides`; фактический PUT: `{name, biography, is_aware_ai, updated_at}` (перехват в браузере). READ-ONLY прод-БД (один SSH-коннект, psql по `POSTGRES_DSN`, только length/md5):
  ```
  -1002661910336|0|d41d8cd98f00b204e9800998ecf8427e
  global|0|d41d8cd98f00b204e9800998ecf8427e
  personas_rows=2
  ```
  Непустых legacy-значений нет — Builder подтверждён. Столбец/данные не тронуты (DDL/миграций в диффе нет).
- `bot_persona.save_persona`: отсутствие ключа = «не менять» (`_field` берёт existing); тест с реальной строкой сохраняет `LEGACY_ХАРАКТЕР_ТЕКСТ`. Пустое legacy не формирует блок (`build_persona_prompt_block('')` — 54 символа, без «Характер»); непустое рендерится «Характер: …» и не склеивается с Core (мой прогон: непустая строка, отсутствующая в Core, осталась в system; `duplicate_owner_character` в fixture — от штатного дубля SOUL-03.6, не от legacy).
- UI-плашка legacy: показывается при собственном значении (stub `is_global=false` → banner=1, PUT без ключа), при унаследованном глобальном в чате скрыта (banner=0).

## 4. Вкладка «Личность» (измерено Playwright-движком и Browser Use)

| viewport | первый блок | textarea h | min-height | coreW/contentW | overflowX | история | «Характер» | console |
|---|---|---|---|---|---|---|---|---|
| 1280×900 | speech-core-editor | 300 | 300px | 1008/1008 | 0 | 1 | 0 | 0 |
| 390×844 | speech-core-editor | 271 (headless 299 в Chrome) | 220px | 350/350 | 0 | 1 | 0 | 0 |
| 320×568 | speech-core-editor | 227 | 220px | 280/280 | 0 | 1 | 0 | 0 |

- Browser Use (реальный Chrome, 1280 и 390): Core первым, на всю ширину, «Развернуть», «Вернуть заводской», чекбокс включения, «Куда сохранить», история — на месте; поле «Характер» отсутствует, ошибок консоли нет.
- Deep-link `#/ai/persona` → `speechSection=persona`, Core загружен. Ссылка «Правила и источники → Редактор Core» (`openSpeechSection('core')`) ведёт в persona и фокусирует `#speech-core-editor` (`document.activeElement.id`). Отдельной страницы `speechSection === 'core'` нет; второго редактора/API/хранилища нет (`/api/speech/core` тот же, routes 77→77).
- Просмотр другой редакции не меняет runtime-выбор: переключение на «Полная» → `speechCoreEdition=full`, `selection.level=compact`, select остался `compact`, записей 0. Открытие вкладки не материализует наследование (0 POST/PUT/DELETE).
- «Приобретённые черты» — ссылка в «Статус»; «Дополнительные настройки» внизу (редакции/runtime, техинфо, ссылки на инспектор/«Все инструкции», legacy только при наличии).

## 5. Изоляция сохранения

- Core сохраняется через `POST /api/speech/block/<block_id>`; идентичность — `PUT /api/persona`. Взаимных записей нет; редакция при сохранении идентичности не переключается.
- Наследование при открытии не материализуется (см. выше).

## 6. Пин routes — честный

- Дифф `web/api/routes.py` от базы: единственный hunk — условие пометки temperature + текст причины; декораторов/эндпоинтов не добавлено.
- Самостоятельный подсчёт: base 77 / candidate 77 endpoint-декораторов, набор путей идентичен; sha256 файла кандидата `b8f63355…c78a` = новый `ROUTES_SHA256_F11` в каноне и копии; `test_round1025_f8_registry` + `test_mca23_planned_vs_actual` — 53 passed. `param_catalog` не менялся, его пин цел.

## 7. Прогоны (сам)

- `tests/test_speech_applicability_core_ux.py` → **13 passed**.
- `test_ur_ui_effective_config + test_soul1_w6_speech_ui + test_evol017_prompt_history_ui` → **68 passed**.
- `test_webapp_round1014_ui + TestEvol028AiHub` → **36 passed, 3 failed**: `TestTraitsRibbon::test_third_ribbon_markup`, `::test_grid_columns_responsive`, `TestStatusLayoutOrderF7::test_f4_third_ribbon_kept_inside_cognition` (5 лент вместо 4). Срез статуса в `index.html` байт-в-байт равен базовому (sha256 `245c1dcd…8cc0`, len 205397) → предсуществующие, не кандидат.
- `test_round1025_f8_registry + test_mca23_planned_vs_actual` → **53 passed**; `test_webapp_api` → **163 passed**.
- node: `ur_ui_settings_test`, `prompt_version_card_test`, `evol_w12_internals_test`, `initiative_ui_rework_test`, `app_methods_dup_keys_guard_test` → все OK.
- RED-утверждение подтверждено независимо: во временной копии кандидата заменены только `web/api/routes.py`, `web/index.html`, `web/app.js` на базовые (git blob равен базовому) → `4 failed, 9 deselected` ровно те же 4 теста. На кандидате — 13 passed.

## 8. Риск-контрпримеры

- (a) непустое legacy, отличное от Core → остаётся в prompt, не склеивается (см. §3).
- (b) пустой legacy → блока характера нет (см. §3).
- (c) Core и Identity по очереди → разные endpoint/хранилища, partial-PUT сохраняет legacy; запись Core не шлёт persona, запись persona не шлёт block (перехват).
- (d) reasoning-модель → карточка показывает состояние речи; temperature-пометка только у температурного ключа (pytest + node).
- Дополнительно: `routes`-тест на `o3-mini` — пресет `active`, три float `inactive` с температурной причиной, значения/источник не изменены; на `gpt-4o` — всё `active`.

## 9. Потери и целостность

- Дифф: только `web/{api/routes.py,index.html,app.js,static/app.css}`, тесты и evidence. `services/*`, схема, миграции, version-пины не менялись; пользовательские редакции Core/Writer/L1 не затрагиваются (открытие страницы ничего не пишет).
- Прод read-only: 2 строки personas, обе с пустым `system_prompt_overrides` (см. §3). Значения настроек не читались/не менялись.

## FINDINGS

### F1 — IN_SCOPE, HIGH, stable_id `SAC-REV-R1-F1`
**Куда сохранить по умолчанию = «Глобально», хотя активен чат; первый Save пишет Core в global.**
- Источник: `2026-11-28-unified-personality-architecture.md` стр. 250 («понятно, в какой области...»), 256 («Не допускать случайной записи чатовой редакции в глобальную...»); существующий контракт P0A-UX §6.3 («дефолт цели — текущий чат»).
- Repro: свежая загрузка `#/ai/speech` (или `#/ai/persona`) с активным чатом `-100500`; Core виден, бейдж области «ЧАТ», но select «Куда сохранить» = `Глобально (все чаты)`; правка + Save → `POST /api/speech/block/core.personality.compact` с телом `{"text":"ТЕКСТ ПРАВКИ В ЧАТЕ","scope":"global",...}` и заголовком `X-Chat-Id: -100500`. После успешного save (reload) select сам становится `chat` — то есть глобальная запись уже произошла.
- Причина (измерено): при входе на вкладку `_loadSpeechCore()` вызывается до применения chat-контекста: первый запрос `/api/speech/core` уходит **без `X-Chat-Id`** (request header `None`), `speechScopeHint` оставляет `global`, `speechLoaded.core=true` блокирует повторный hint. В базе Core грузился только при явном открытии и получал `chat`.
- Влияние: не только текст, но и `saveSpeechCoreLevel`/`saveSpeechCoreEnabled` (переключатель «Ядро включено в речь», выбор full/compact) уйдут в global при первом действии в чате. Противоречие «ЧАТ» ↔ «Глобально (все чаты)» видно и на desktop, и на 390/320.
- Ожидаемо: при активном чате цель по умолчанию = этот чат; либо явно «наследуемое/глобальное» без риска записи; состояние должно быть однозначным.
- Фактически: global (см. `probe4.json`, `browseruse-desktop-1280.png`, `tests/ui_p0a_ux_speech_compact_e2e.py` FAIL save-390/scope-390).
- Диспозиция: исправить причину (загрузка/подсказка scope после chat-контекста либо сброс дефолта при открытии), добавить регресс-ассерт «первый Save Core в чате → scope=chat».

### F2 — IN_SCOPE, MEDIUM, stable_id `SAC-REV-R1-F2`
**Изменённый кандидатом `tests/ui_p0a_ux_speech_compact_e2e.py` красный на кандидате; на базе — 0 failures.**
- Мой прогон на кандидате: 11 FAIL + падение: 9× «в ⋯-меню нет пункта «Вернуть заводской»» (кнопка перенесена в блок — контракт соблюдён, ожидание теста устарело), FAIL save-390 (scope global — F1), FAIL scope-390 (дефолт global — F1), затем `Page.select_option` timeout: `[data-speech-core-editions] summary` нажимается дважды (строки 1262 и 1290), details закрывается, select скрыт.
- База (тот же скрипт базовой версии на базовых `web/*`): `ИТОГ: failures=0, POST=21`.
- Ожидаемо: изменённый harness зелёный на кандидате; проверка «Вернуть заводской» обновлена под кнопку; details открывается один раз.
- Диспозиция: исправить тест (и F1), прогнать suite до зелёного; без этого обязательное UI-доказательство неполно.

### F3 — IN_SCOPE (артефакт планирования), MEDIUM, stable_id `SAC-REV-R1-F3`
**Карта personality не покрывает весь подраздел «Область применения и наследование».**
- В `requirements-map-personality.json` строки источника 248–260 отсутствуют (есть только заголовки 246 и 262 как context); т.е. 52 required не включают ровно те требования (250/256 и др.), которые нарушает F1. `additional_requirements` пуст.
- Ожидаемо: каждая строка владельческого источника в объёме — в карте; acceptance F1 — в required.
- Диспозиция: PM/Orchestrator добавляет покрытие и acceptance до повторного ревью; код-фикс — по F1.

### F4 — BACKLOG_ONLY (предсуществующее), stable_id `SAC-REV-R1-F4`
- `tests/ui_prompt_version_card_e2e.py`: 7 failures (`[data-prompt-history-toggle]` не виден в библиотечном редакторе промптов) — идентично на базе (`failures=7` в обоих прогонах). Не связано с диффом; отдельная задача при необходимости.
- Предсуществующие red `test_webapp_round1014_ui` (3) подтверждены байт-идентичным срезом статуса; остальные заявленные Builder'ом red не перепроверял (файлы вне диффа).

## Ограничения доказательств

- Стенд — реальные `web/*` кандидата + route-стабы `/api/*`, не production. Прод подтверждён только read-only запросом personas (length/md5) и не разворачивался.
- Browser Use: реальный Chrome, но initData отсутствует (гостевой stub); проверены рендер/разметка/видимость, не серверная авторизация.
- Карты в рабочем дереве master: все items `PENDING` (evidence не проставлен) — ожидаемое состояние до действий Orchestrator; на вердикт не влияет.
- Временные артефакты: стенд остановлен, временные копии/архивы удалены; остались логи/скриншоты/скрипты в этой папке.

## RAW (sha256)

- probe3.json `404fcc2c…9285b5` — layout/links/PUT
- probe4.json `2921639e…667956` — scope/POST body/after-save
- probe5.json `afb5cd33…b0e927` — legacy banner own/inherited + PUT
- e2e-p0a.log `51fe0291…06d74b` — кандидат: 11 FAIL + crash
- base-p0a.log `d46cfca8…eb8f09` — база: failures=0
- pvr.log `754d199d…189b50`, pvr-base.log `3a13be6a…7f7c05` — 7/7 предсуществующие
- red.txt `4d04379b…e4993f` — RED 4 failed/9 deselected
- t1.txt `9f483f31…c888392`, t2a.txt `97f93d15…50ca15`, t2b.txt `45a39da3…4f1d46`, t3.txt `128ef38c…53f7e`, t4.txt `0be3e0af…387027`, js.txt `b4c91061…d1ad35`
- browseruse-desktop-1280.png `8ddcaf26…2212f`, browseruse-mobile-390.png `07acb512…a6d1`