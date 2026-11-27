# Ре-ревью корректировки r2 — SAC-S1 / personality-core UX

- Дата: 2026-11-28
- Кандидат: `1b28fa4d602d3d61592f59c532cfe79d422eacff` (tree `ef483c6edf315cc4be097762c072275522250dff` — совпал с заданием), ветка `feat/speech-applicability-core-ux`
- Кодовый коммит: `2d4bb2427c957f53e957f72481d09fcffd75d918` (tree `a668c54f16dc0754bdee38e4435f2c70895509b9`); `2d4bb2427..HEAD` — только evidence (corrective-r2 md + 2 PNG)
- База: `0f59db8e1` (ancestor подтверждён; 5 коммитов), worktree чист на момент проверки
- Worktree: `.../worktrees/c742e4de9e92c489/speech-applicability-core-ux-fb0425f048bb-6f9fc4ad`
- Режим: read-only. Продукт/тесты/планы не редактировались; production не затрагивался, кандидат не разворачивался.
- Предыдущие ревью: `review-r1/review-r1.md`, `review-r1b/review-r1.md` (обе NEEDS_FIXES).

## ВЕРДИКТ: NEEDS_FIXES

Одна IN_SCOPE находка (`SAC-REV-R2-F1`, MEDIUM, блокирующая): `lockAuth` помечает
контекст области «известным» навсегда, поэтому после восстановления авторизации
(«Попробовать снова») speech/persona-загрузчики больше не ждут `loadAccessCtx` и
первый запрос уходит без `X-Chat-Id`; цель сохранения остаётся «Глобально» при
активном чате. Это остаток того же дефекта F1, а не новый класс.

Все три заявленных блокера r2 (F1 основной путь, F2 e2e, F2b подпись) **закрыты**
для штатных сценариев; RED/GREEN воспроизведены независимо, e2e и профильные
прогоны совпали с evidence, реальный Chrome подтверждает UI. Ниже — точная
граница: что исправлено, что осталось.

## 1. F1 scope — основная часть ИСПРАВЛЕНА, остаток блокирует

### Что проверено и подтверждено
- `web/app.js`: `chatCtxReady: false`, `_markChatCtxReady()`, `_whenChatCtxReady()`;
  `loadAccessCtx` помечает готовность ПОСЛЕ применения `activeChatId`;
  `_loadSpeechCore`, `loadSpeechOverview`, `loadPersona` ждут до первого `api()`;
  `_loadSpeechCore` выставляет `speechScope.core = speechScopeDefault()` только если
  владелец не трогал select (`speechScopeTouched`).
- `api()` добавляет `X-Chat-Id` из `this.activeChatId` (только при не-null).
- Поведенческий тест `tests/js/speech_core_scope_ctx_test.js` (реальные `methods`,
  стаб только `api()`, `loadAccessCtx` вызывается тестом, негативный контроль B).
- Мой прогон на кандидате: `SPEECH-CORE-SCOPE-CTX-OK`, rc=0.
- RED на базовом `web/app.js` (`git show 0f59db8e1:web/app.js`, `APP_JS=... node ...`):
  ровно 5 провалов — Core ушёл до области, порядок
  `["/api/speech/core","/api/access/me","/api/access/chats"]`, цель `global`,
  POST `scope:"global"`, ожидание области отсутствует. Совпало с evidence.
- Ассерты читал: проверяют порядок запросов (core после access/chats), реальный
  `saveSpeechCore()` → тело POST `scope:"chat"` и текст черновика, и негативный
  контроль (глобальная область остаётся `global`). B-ассерт «ожидание действует и
  без чата» красный и на базе — это страж механизма, а не дискриминатор F1; сам
  фикс дискриминируют A-ассерты.
- Статический `test_speech_loaders_wait_for_chat_context` на базе — RED
  («до loadAccessCtx контекст области неизвестен»), на кандидате GREEN (15 passed).
- Реальный Chrome (Browser Use, хост-стаб `/api/*` кандидата): select «Куда
  сохранить правку характера» = `chat` при бейдже «ЧАТ», строка источника
  «переопределено для чата «Чат A»». То есть пользовательский исход F1 на штатном
  входе исправлен.

### Остаток (IN_SCOPE, блокирующий): SAC-REV-R2-F1
`lockAuth()` вызывает `_markChatCtxReady()` и тем самым необратимо объявляет
контекст известным. Но после блокировки контекст НЕ известен; при последующем
успешном входе `retryInitData()` запускает `loadAccessCtx()` и сразу же (синхронно)
`setTab(activeTab)`. Загрузчики видят `chatCtxReady === true` и уходят в `api()`
раньше, чем применён `activeChatId` → запрос без `X-Chat-Id` → сервер отдаёт
глобальные данные, а `speechScope` для нетронутых разделов остаётся `global`.

Воспроизведение (node-проба, реальные `methods`/`retryInitData`, управляемые
промисы для честной сетевой задержки; файл `probe_retry_ctx5.js` рядом с отчётом):
- вход без Telegram-контекста → `lockAuth()` (`chatCtxReady=true`);
- пользователь кликает раздел «Личность» в навигации (она вне `<main v-else>`,
  `shellNavTo`→`navigateTo`→`applyRoute`→`setTab` без auth-гейта) → 401;
- «Попробовать снова»: `SENT_BEFORE_ACCESS_CTX =
  ["/api/access/me","/api/speech/overview","/api/persona"]`;
- реальные ответы без заголовка (как отдал бы backend) → после применения области:
  `activeChatId=-100500`, `scope.core=global`, `scope.style=global`,
  `personaDraft.name="ГЛОБАЛЬНОЕ ИМЯ"`, `personaMeta.scope="global"`.
- Итог в UI: бейдж области «ЧАТ», но цель сохранения «Глобально (все чаты)»;
  первое сохранение стиля/выражения уйдёт `scope:"global"`, а `savePersona`
  отправит в этот чат глобальные значения (PUT уже с `X-Chat-Id`).

Ожидаемо: контекст области считается известным только после `loadAccessCtx`
(как заявлено в самой коррективе); после повторного входа загрузчики снова ждут
область, а не только «разблокируются» при 401.
Фактически: после `lockAuth` ожидание больше не включается.
Диспозиция (минимально): в `retryInitData()` (и/или при снятии `authLocked`)
сбросить `chatCtxReady=false` и `_chatCtxWaiters=[]` до `loadAccessCtx()`, либо
вызывать `setTab/applyRoute` внутри `loadAccessCtx().then(...)`; в `lockAuth`
отпускать ожидающих отказом/таймаутом, не объявляя контекст готовым.
Доступность: `hasSidebar` зависит только от `shellMode`, а не от `me`, поэтому меню (desktop) и drawer (mobile) отрисованы при заблокированном входе; тот же путь возможен после серверного 401 на старте + «Попробовать снова». Влияние: MEDIUM — нужен нештатный вход (нет initData или серверный 401 при старте)
и клик по разделу до восстановления; но последствие — запись не в ту область,
тот же класс, что исходный F1. Первичный сценарий F1 при этом исправлен.

Стабильные ID: `SAC-REV-R1-F1` (основной путь — RESOLVED), `SAC-REV-R2-F1`
(остаток, OPEN, блокирует).

## 2. F2 e2e — RESOLVED
- Мой прогон: `python tests/ui_p0a_ux_speech_compact_e2e.py` →
  `== ИТОГ: failures=0, POST=21` (реальные `web/index.html|app.js|app.css`
  кандидата, route-стабы `/api/*`).
- Двойного toggle больше нет (второй клик по `summary` удалён); «Вернуть заводской» —
  видимая кнопка `[data-speech-core-factory]` в блоке Ядра, проверяется во всех
  layout-сценариях. Сценарий `runtime-vs-view` зарегистрирован в `main()` и
  выполняется (иначе `fail()` дал бы failures>0); e2e проверяет не только
  присутствие, но и содержимое строк.

## 3. F2b подпись «Действует» vs «Просмотр» — RESOLVED
- `web/index.html`: `[data-speech-core-runtime]` читает только
  `speechCore.selection.level`; просмотр — отдельная строка
  `[data-speech-core-view-state]` с «не влияет на ответы» при расхождении.
- Статический `test_runtime_edition_label_is_not_the_viewed_one`: на базовом
  `index.html` — RED («подпись «действует» не должна читать просматриваемую
  редакцию»), на кандидате GREEN (в составе 15 passed).
- e2e `runtime-vs-view` (390): runtime compact+заводская, просмотр full+владельческая;
  после переключения просмотра runtime-строка побайтово та же, select остаётся
  `compact`, строка просмотра «Просмотр: полная редакция · не влияет на ответы».
- Реальный Chrome 1280 и 390: до переключения
  `runtime="Действует: компактная редакция — выбрана вами · ваша редакция"`,
  `view="Просмотр: компактная редакция"`; после клика «Полная» runtime-строка
  не изменилась, `view="Просмотр: полная редакция · не влияет на ответы"`,
  runtime-select=`compact`. Скриншоты: `browseruse_persona_1280.png`,
  `browseruse_persona_1280_fullview.png`, `browseruse_persona_390.png`.

## 4. Регрессии подтверждённого — без изменений
- Поля «Характер» нет: в `#speech-persona` 2 textarea (Ядро + биография),
  label с «Характер» — 0 (проверено в реальном Chrome), привязки
  `personaDraft.system_prompt_overrides` в разметке нет.
- Legacy-баннер только при собственном непустом значении:
  `v-if="personaLegacyCharacterText()"`, функция возвращает '' для пустого и для
  унаследованного глобального в чате.
- Core и Identity изолированы: Core — `POST /api/speech/block/<block>`;
  Identity — `PUT /api/persona` с телом `{name, biography, is_aware_ai, updated_at}`,
  ключ `system_prompt_overrides` не отправляется (partial-PUT сохраняет legacy).
- Пин routes честный: sha256(`web/api/routes.py`) =
  `b8f63355495c388a4240f9a96a0bebc3f1a99af663a7883ddfc4ab352a13c78a`;
  `test_round1025_f8_registry`/`test_mca23_planned_vs_actual` зелёные; диффа
  `web/api`, `services`, `config` от базы нет.
- Вкладка «Личность»: Core первым (`#speech-core-editor` на позиции 296 в секции),
  4 блока (Ядро, Идентичность, Приобретённые черты, Дополнительные настройки).

## 5. Прогоны (мои, кандидат, .venv py3.12, node v24.16.0)
| Прогон | Результат |
|---|---|
| `pytest tests/test_speech_applicability_core_ux.py -q` | **15 passed** |
| `test_ur_ui_effective_config + soul1_w6_speech_ui + evol017_prompt_history_ui` | **68 passed** |
| `test_persona_api + round1025_f8_registry + mca23 + webapp_api + speech_mobile_entry` | **242 passed** |
| `test_webapp_js_unit.py` | **43 passed, 7 failed** — ровно заявленные |
| `test_webapp_evol_w10_sections.py -k "not live_render"` | **39 passed, 5 failed** — ровно заявленные |
| `ui_p0a_ux_speech_compact_e2e.py` | **failures=0, POST=21** |

Предсуществующие red подтверждены по источнику, а не по словам Builder:
- `routing`, `round1024_image_key`, `round1025_f7_permsoc`:
  `this._embedModelSwapGuard is not a function` — тестовый контекст `pctx` не
  содержит метод, который `persistItems` вызывает и в БАЗОВОМ `app.js`
  (база: вызов на строке 32909, кандидат: 32949 — сдвиг из-за добавленных строк);
- `hotfix7/8/9/10`: тест пинит `APP_VERSION = "2.58.255"`, фактически 2.58.258;
  `config/settings.py` кандидатом не менялся;
- `TestEvol027Catalog` (4): в базовом `index.html` 0 вхождений
  `data-module-scope-toggle`/`data-module-managed-link`/`moduleHealthView` —
  те же провалы без кандидата;
- `TestEvol030…audit`: тест ищет `matrixRoleToggle: async function`, в базе
  `matrixRoleToggle: function` (стр. 36390) — идентично кандидату.

## 6. Browser Use (реальный Chrome)
- Инструмент доступен и использован: локальный хост-стаб отдаёт `web/*` кандидата и
  те же `/api/*`-ответы, что и обязательный Playwright-harness (SDK Telegram —
  заглушка), т.е. это не production-бэкенд.
- 1280×900 и 390×844: иерархия «Ядро → Идентичность → …» на месте, Core 350 px на
  390 (без горизонтального скролла, overflowX=false), «Действует/Просмотр»
  читаемы, select `chat`, поле «Характер» отсутствует, консольных ошибок нет
  (только `/favicon.ico:404`).
- Ограничение: серверная авторизация/реальный backend не проверялись (стаб), как и
  в предыдущих раундах; production не использовался.

## 7. Что осталось открытым и что закрыто
- RESOLVED: `SAC-REV-R1-F1` (штатный вход), `SAC-REV-R1-F2`, `SAC-REV-R1B-F1`,
  `SAC-REV-R1B-F2`.
- OPEN (блокирует): `SAC-REV-R2-F1` — latch `chatCtxReady` после `lockAuth`.
- BACKLOG_ONLY (предсуществующее, не блокирует): перечисленные red-ы JS/W10;
  отдельно — после 401 раздел не перезагружается сам при повторном входе
  (`speechSection` уже выставлен), пользователю нужен «Обновить данные»; это
  свойство существующего экрана, не диффа r2, но пересекается с починкой
  `SAC-REV-R2-F1` (если чинить через `loadAccessCtx().then(...)`, стоит проверить
  и этот сценарий).

## Ограничения доказательств
- Стенды: Playwright-стабы кандидата (обязательный harness) и Browser Use на
  локальном хост-стабе; production не разворачивался.
- `SAC-REV-R2-F1` воспроизведён node-пробой на реальных `methods` и
  `retryInitData`; UI-путь (клик в навигации при заблокированном входе) установлен
  по разметке и вызовам (`nav` вне `<main v-else>`, `shellNavTo` без гейта), а не
  прокликан в Chrome — это ограничение, а не отсутствие улики.
- e2e/тесты показывают поведение только со стабами `/api/*`.

## Covered IDs
- `SAC-REV-R1-F1`, `SAC-REV-R1-F2`, `SAC-REV-R1B-F1`, `SAC-REV-R1B-F2`, `SAC-REV-R2-F1`
- P0A-UX §6.3/§6.4, §5.2-§5.4 (прогоны), SAC-CORE-FIRST / SAC-CORE-ON-TAB


