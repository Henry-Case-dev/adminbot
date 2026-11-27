# Точечное ре-ревью r3 — SAC-REV-R2-F1 (единственная блокирующая находка r2)

- Кандидат: `b404d7b1f4e8b6cf3f289d1831c3c3f595425841` (tree `1435310b…`), evidence-тип
  `80d1cb625` (`corrective-r2-2026-11-28.md`, sha256 `572eda64…` — пересчитал,
  совпадает с `.sha256`-файлом). Ветка `feat/speech-applicability-core-ux`,
  worktree `…/speech-applicability-core-ux-fb0425f048bb-6f9fc4ad` (HEAD = evidence-тип,
  рабочее дерево чистое). База r3: `1b28fa4d6`.
- Предыдущее ревью: `evidence/review-r2/review-r1.md` (sha `470a645b…`); F1 штатный
  путь, F2 e2e, F2b подпись, отсутствие «Характера», legacy, пин routes — приняты и
  НЕ переоткрывались. Проверялась только регрессия правки F1.
- Окружение: node v24.16.0, py3.12 (`.venv`), Playwright chromium (harness), Browser Use
  (реальный Chrome), локальный стаб `evidence/review-r2/serve_ui.py` (127.0.0.1:8871,
  route-стабы `/api/*`, SDK-заглушка). Production не использовался.

## 1. Что реально сделано в кандидате (source, не пересказ Builder)

`web/app.js` (diff `1b28fa4d6..b404d7b1f`, +32/−10 в 3 местах):
- `lockAuth()` (15249): `authLocked=true`; `chatCtxReady=false`; больше **не** зовёт
  `_markChatCtxReady()`, а только `_releaseChatCtxWaiters()` — ожидающие отпускаются,
  область готовой НЕ объявляется.
- Новый `_releaseChatCtxWaiters()` (15687) — отдельный примитив; `_markChatCtxReady()`
  = `chatCtxReady=true` + release (единственный вызов — из `loadAccessCtx`, 15747).
- `_whenChatCtxReady()` (15698): при `authLocked` резолвится сразу (иначе «Загружаем…»
  навсегда), готовность при этом не выставляется.
- `retryInitData()` (15266): `self.setTab(self.activeTab)` перенесён внутрь
  `loadAccessCtx().then(...)` (15295) и удалён из синхронного хвоста — вкладка/её
  загрузчики стартуют только после применения области.
Проверил вызывающих: `lockAuth` — 4 точки (boot без initData, `me==null`, retry без
initData, retry `me==null`), `authLocked=false` — только `retryInitData`, и в нём
всегда следует `loadAccessCtx()`. Висячего состояния «locked снят, но ctx не
разрешён» нет. `_whenChatCtxReady` — 3 загрузчика (overview, Core, persona); их 401
обрабатывается (`loadSpeechSection` catch, `loadPersona` catch, `loadSpeechOverview`
catch) и все `finally` снимают loading-флаги.

## 2. Ревьюерская проба `probe_retry_ctx5.js` (кандидат vs база)

```
кандидат: SENT_BEFORE_ACCESS_CTX=["/api/access/me"]           PROBE=OK
база 1b28: SENT_BEFORE_ACCESS_CTX=["/api/access/me","/api/speech/overview","/api/persona"]  PROBE=SPEECH_PERSONA_BEFORE_ACCESS_CTX
```
RED исходного нарушения воспроизведён на базе, GREEN на кандидате.
Честная деталь: в этой пробе `api()` подменён и отдаёт всегда глобальный payload,
поэтому печатаемое `scope.core` = `global` и на базе, и на кандидате — это свойство
заглушки, не кандидата. Фактические `X-Chat-Id` и `scope=chat` проверены ниже (E,
S2/S3, реальный UI) — там, где `api()` настоящий.

## 3. Мои прогоны (кандидат)

| Прогон | Результат |
|---|---|
| `node tests/js/speech_core_scope_ctx_test.js` | **SPEECH-CORE-SCOPE-CTX-OK**, rc 0 |
| `APP_JS=<1b28fa4d6:web/app.js> node tests/js/speech_core_scope_ctx_test.js` | **RED, ровно 10 упавших проверок** (C latch, D ordering, E `X-Chat-Id=null`) — совпадает с заявленным RED в evidence |
| `pytest tests/test_webapp_js_unit.py -q` | **43 passed, 7 failed** |
| `pytest tests/test_speech_applicability_core_ux.py -q` | **15 passed** |
| `python tests/ui_p0a_ux_speech_compact_e2e.py` (Playwright chromium) | **failures=0, POST=21** |

7 red-ов — те же, что в r2: `routing`, `round1024_image_key`,
`round1025_hotfix7/8/9/10_shell…`, `round1025_f7_permsoc_local`
(`_embedModelSwapGuard is not a function` в тестовом `pctx`; hotfix7-10 пинят
`APP_VERSION = 2.58.255` при фактической 2.58.258). Набор имён совпадает с
зафиксированным в `review-r1.md`; новые красные не появились.

## 4. Независимые риск-контрпримеры (мой пробник, реальный `api()`, кандидат vs база)

Скрипт: `rev-speech4/probe2.js` (build из `captured.methods`, `fetch`-стаб с записью
заголовков). Значения — фактические.

**S1 — lockAuth при открытой «Личности» (вечный лоадер?):**
кандидат: `speechLoading=false, speechSectionLoading=false, personaLoading=false,
waiters=0, chatCtxReady=false, speechError="", toasts=0`.
База: те же флаги, но `chatCtxReady=true` (именно дефект). → 401 при загрузке даёт
завершённую загрузку без «Загружаем…», область не помечена готовой. PASS.

**S2 — retry, сервер отвечает 401 на speech/persona:**
кандидат: все loading=false, `toasts=0` (401 не шумит), число запросов стабильно
(нет retry-шторма), порядок
`["/api/me","/api/access/me","/api/access/chats","/api/speech/overview@chat","/api/speech/core@chat","/api/persona@chat","/api/persona/self-model@chat"]`.
База: `["/api/me","/api/access/me","/api/speech/overview","/api/speech/core","/api/persona","/api/access/chats",…]`
— overview/Core/persona уходят ДО области и **без** `X-Chat-Id`. PASS (кандидат),
RED (база).

**S3 — повторный retry после успеха (дубли):** кандидат и база дают одинаковые
счётчики: `access/me=2, overview=2, persona=2, core=1`, второй retry добавляет 4
запроса (`/api/me`, `/api/access/me`, `/api/access/chats`, `/api/speech/overview`).
Дублирование при повторном retry существует и в базе → это НЕ регрессия F1, а
предсуществующее свойство (`retryInitData` вызывает `setTab` заново; guard из
комментария 14793 `retriedOnce` не реализован). Разница кандидата — только порядок
(после области). BACKLOG_ONLY.

**S4 — глобальная область («Весь бот»):** `activeChatId=null`,
`overview_chat_header=null`, `persona_chat_header=null`, `scope.core="global"`,
`scope.style="global"`, `personaMeta.scope="global"`, и на кандидате, и на базе. PASS.

**S5 — явный выбор владельца не перетирается:** `speechScopeTouched={core:true,
style:true}`, `speechScope={core:'global',style:'global'}`, сервер отдаёт `scope:chat`
→ после retry `scope.core="global"`, `scope.style="global"`, `touched` сохранён, при
этом сам запрос Core уходит с `X-Chat-Id=-100500` (область запроса ≠ цель сохранения).
На базе `core_chat_header=null` (следствие дефекта). PASS на кандидате.

## 5. Реальный UI (Browser Use, Chrome) — 1280×900

- Стаб `serve_ui.py` (кандидат + route-стабы `/api/*`), 1270 px контента.
- Через реальный Vue-инстанс страницы выполнил именно ретрай-сценарий:
  `lockAuth('…')` на открытой «Личности» → в DOM появился блокирующий баннер и
  «Попробовать снова», `chatCtxReady=false`; затем `authLocked=false; retryInitData()`.
- Итог в живом состоянии: `chatCtxReady=true, authLocked=false, activeChatId=-100500,
  speechLoading=false, speechSectionLoading=false, personaLoading=false,
  speechCore загружен, scope('core')='chat'`, подстроки «Загружаем» в тексте нет
  (indexOf = −1), баннер исчез. «Личность» отрисована: Ядро личности (первым),
  «включено в речь», «Источник: переопределено для чата «Чат A»», select
  «Только этот чат», подпись «сейчас: этот чат …», поля «Характер» нет.
- Скриншот: `rev-speech4/browseruse_persona_retry_1280.png` (1280×900, 84 430 B).
- Ограничение (как в r2): бэкенд — route-стаб, не production; серверная авторизация
  не проверялась.

## 6. Влияние на затронутые инварианты (регрессия правки)

- Штатный вход (R1-F1): `loadAccessCtx` по-прежнему единственный вызов
  `_markChatCtxReady`; mounted-путь не менялся → не переоткрываю.
- e2e/сабмиты: `ui_p0a_ux_speech_compact_e2e.py` failures=0, POST=21 — сохранение
  цели (chat) не сломано.
- Сохранение глобально (`scope:"global"`) — S4 PASS; явный выбор — S5 PASS.
- Иные вызывающие `lockAuth` после первого показа: их путь ведёт только в
  `retryInitData`, который снова разрешает область — висячего состояния нет (проверено
  и кодом, и S1/S2).
- Тесты: в `tests/js/speech_core_scope_ctx_test.js` добавлены секции C-утверждение,
  D и E; удалений/ослаблений утверждений нет (единственная правка `makeCtx` —
  `if (api) ctx.api = api`, чтобы секция E работала с настоящим `api()`). E — не
  тавтология: RED на базе ловит отсутствие `X-Chat-Id` и неверный порядок.

## 7. Находки

| ID | Класс | Суть | Статус |
|---|---|---|---|
| `SAC-REV-R2-F1` | IN_SCOPE (r2), блокировала | latch `chatCtxReady` после `lockAuth`; первый Core/overview/persona уходил до `/api/access/*` без `X-Chat-Id` | **RESOLVED** на `b404d7b1f` (код + probe + S1/S2/S3/S5 + реальный UI) |
| `SAC-REV-R3-B1` | BACKLOG_ONLY | повторный `retryInitData` (позднее `ready`/двойной клик) дублирует `/api/me`, `/api/access/me`, `/api/access/chats`, `/api/speech/overview`; внутри одного `setTab('speech')` persona грузится дважды (`/api/persona` + повторный в ветке `id==='persona'`) | предсуществующее, **идентичные счётчики на базе** (2/2/2/1), не блокирует; guard `retriedOnce` из комментария 14793 остаётся нереализованным |
| `SAC-REV-R3-B2` | BACKLOG_ONLY | retry/`setTab` перечитывает persona и затирает несохранённый `personaDraft` (dirty не учитывается); `lockAuth` не сбрасывает черновики | предсуществующее (та же механика в базе), пересекается с r2-наблюдением «после 401 нужен “Обновить данные”»; не блокирует |
| — | BACKLOG_ONLY (перенос) | 7 предсуществующих red-ов JS-unit (`_embedModelSwapGuard`, пин `APP_VERSION`) и 5 red-ов W10 | без изменений, не блокируют |

Новых IN_SCOPE / CRITICAL_OUT_OF_SCOPE находок нет. Картина правки безопасна:
поведение при 401 не подвешивает экран, глобальная область и явный выбор владельца
сохранены, стоимость дублей не выросла относительно базы.

## 8. Ограничения доказательств

- Стабы кандидата (Playwright route-стабы + локальный хост-стаб Browser Use); реальный
  backend/авторизация/production не проверялись, production не деплоился.
- `scope=chat` доказан через настоящий `api()` (секция E и мои S2/S3/S5) и через
  реальное состояние Vue-инстанса; в исходной `probe_retry_ctx5.js` `scope` печатается
  из всегда-глобальной заглушки и как индикатор не годится.
- Дубли запросов измерены на моём стенде (fetch-стаб); на реальном backend сетевые
  счётчики не сверялись — это BACKLOG_ONLY, не критерий приёмки.
- Проверял только правку F1 и её окрестность; ранее принятые пункты r2 не
  переоткрывались.

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION** — `SAC-REV-R2-F1` устранена; регрессий правки не
найдено. Открытых блокирующих находок нет; `SAC-REV-R3-B1`, `SAC-REV-R3-B2` — в
очередь как BACKLOG_ONLY.
