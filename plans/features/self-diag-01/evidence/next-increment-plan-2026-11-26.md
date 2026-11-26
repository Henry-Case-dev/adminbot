# SELF-DIAG-01 — следующий инкремент (PM, read-only) — 2026-11-26

Роль: PM, planning prep. Продукт/тесты/карта/очередь не менялись. Сессия: `ses_de9481ef3ffeIZy36o5674zfb7`.

## 1. Фактическое состояние

| Объект | Значение |
|---|---|
| Карта | `plans/features/self-diag-01/requirements-map.json`, sha256 `ec412af3cea526b1e49e4880cd197d8241a0f42243ba4a2bbb5cb000faa8def8` |
| Привязка карты | `d20a7f73…` / **2.58.199** (`deployed_version` в карте) |
| Реальный прод | `ffdc6eadf` / **2.58.251**, identity `verified_deployed` (2026-11-26T00:28Z), rollout `a64ecb89b`/2.58.250 |
| Очередь | `self-diag-01`, queue 6, P0, `execution_state=queued`, `blocked_by=[]`, `continues_in=smart-execution-reliability-01#stage-H` |
| Delivery-gate (перепроверен сейчас) | `engineering_delivery=PASS`, `acceptance=PENDING_FUTURE_EVIDENCE`, `stage=delivery inventory=324 manual=76 scoped=212 errors=0`, 40 deferred |
| Строки | 206 unique req_id: **166 VERIFIED / 40 READY_FOR_LIVE / 0 PENDING / 0 REVIEW** |
| Активный лейн | Builder 2.58.252 (`681bf976d`, полный M1-C) на `release/mod-acl-m1c-2.58.252`; self-diag файлы не трогает, кроме двух (см. §6) |

**Дрейф с момента приёмки.** Код эпика жив, но между `d20a7f73` (последняя приёмка) и `ffdc6eadf` изменились его носители:
`services/source_reader.py` **+3068/−**, `services/checkup_service.py` +738, `handlers/checkup.py` +207, `services/diagnostic_collector.py` +136, `services/evidence_bundle.py` +114, `services/runtime_probes.py` +65, `services/output_projection.py` +5.
Побайтово те же: `services/diagnostic_policy.py`, `services/prompt_readback.py`, `handlers/prompt_readback.py`, `services/deploy_identity.py`.
Следствие: доказательства 2.58.199 формально не описывают текущий прод. Это не дефект, но любая live-приёмка обязана сниматься на фактически выложенном SHA.

**Две строки не закрываются доказательствами вообще** — код сам объявляет их недоступными:
`web/api/routes.py:4720-4724` возвращает `golden_eval: {available: false, reason: "golden_set_d7"}`, `queue_growth/db_growth: {available: false, reason: "no_time_series_store"}`. В `evidence` этих строк это уже записано честно: «hypothesis-share/golden eval/history growth по-прежнему честно null/available=false — источников нет» (`binding-d6-d5e97727…` §4). Это `SD1-D6-19` и `SD1-D6-20` (см. §5).

## 2. Рекомендуемый инкремент — `SP-DIAG-PD2` (evidence-only, на выложенном SHA)

Единственная работа эпика, которую агент может выполнить полностью и без конфликта с релизным поездом: **read-only пост-деплой приёмка поверхностей самодиагностики на фактически выложенном SHA** + честная фиксация остатка. Ноль продуктовых правок, ноль записей в очередь/карту.

Почему это не бухгалтерия: сантайзер, гейт прав чекапа и prompt-readback последний раз проверялись на 2.58.199; с тех пор изменены `checkup_service` (+738), `handlers/checkup` (+207), `output_projection` (+5). Регрессия утечки секрета в реальных чатах владельца — P0-инцидент, и это первая проверка данного контракта на текущем коде.

### 2.1. Строки в scope и наблюдаемая приёмка

| Строка | Что наблюдается (без новых продуктовых правок) |
|---|---|
| `SD1-AC-21` | AST/исходники на выложенном SHA: `DENIED_ARGUMENT_KEYS` (`runtime_probes.py:152-156`: command/shell/sql/path/url/dsn/token) отвергает аргументы модели; в `source_reader` нет `subprocess/exec` (тест-инвариант). |
| `SD1-GRAL-01` | Повтор аудита «нет второго агента/оркестратора/tool-loop/телеметрийного стора/словаря интентов/произвольного shell/динамического SQL» на `ffdc6eadf` (перенос `anti-hardcode-audit-76fcb829.md` на текущий SHA). |
| `SD1-GRAL-04` | Effective-state: `module_registry.py:722` `flags.checkup_enabled: True`, `settings.CHECKUP_ENABLED` default True, `param_catalog.py:1757`; на проде — digest `bot_settings` + отсутствие/наличие чатовых override; `permission_denied/unavailable` вместо падения. |
| `SD1-D6-03` | `prompts.checkup_system_prompt`: effective bytes/hash в БД против зафиксированного на 2.58.199; файл-носитель `prompt_readback.py` побайтово тот же; выкладка не создаёт новую ревизию. |
| `SD1-D6-07` | Один авторизованный вызов `/api/status/self-diagnosis`: в payload присутствуют процесс/память/диски, job statuses, deployed identity, log backend; commit metadata — `attempted|unavailable`, не «тишина». |
| `SD1-D6-12` | Payload + рендер «Обзор»: `runtime` (type/PID/uptime/deployed_sha), `sources[]` (declared/configured/status/last_observed), `missing_evidence.count`, `code_check`. |
| `SD1-D4-09` | Ограниченная попытка commit metadata на каждый чекап: событие/поле в bundle с бюджетом, без вытягивания tree/diff. |
| `SD1-EVD-01` | Один collector для чекапа и tool-loop: один и тот же набор structured facts в обоих путях (in-process boundary-прогон + отсутствие второго сборщика). |
| `SD1-D7-01` | Прогон на выложенном SHA: `test_tool_result_never_leaks_secret`, `test_every_credential_source_value_is_redacted`, `test_incomplete_secret_sources_block_raw_tool_result_and_final`, `test_checkup_report_redacts_secrets` + secret-scan реального payload. |
| `SD1-D7-04`, `SD1-D7-05`, `SD1-D7-06` | Наличие и связность: локальные тесты + независимое ревью + прод-проверки; строка housekeeping в handoff; отчёт «выполнено/всего, этап, кто, что выложено, замеры, ограничения» — ссылками, без пересказа. |
| `SD1-AC-11` (частично) | Матрица API: нет initData → 401; битая подпись → 401; чужой `chat_id` → 403/deny; member получает только public-снимок, не admin-набор. |
| `SD1-D2-32`, `SD1-AMX-01` | Playwright (реальный Chrome, 1440×900 и 390×844): подраздел «Самодиагностика» в существующих «Доступах» и модуль «Обзор» отрисованы, значения реальные, защищённые данные не показаны. Только чтение, без сохранений. |
| `SD1-AMX-06` (частично) | Понятность матрицы (переключатели, объяснение эффективных прав, причина allow/deny) — рендер; «переживают рестарт» — не в этом прогоне (см. §4). |
| `SD1-COR-AC-A` | `journalctl` под пользователем сервиса читает текущий invocation (rc=0, свежие записи), и этот же источник виден в runtime-фактах. |

**Ожидаемо закрывается привязкой: 12–15 из 40.** Остальные — §3/§5.

### 2.2. Write scope

- `plans/features/self-diag-01/evidence/postdeploy-2-2026-11-26/` (новый каталог: `run.md`, `identity.txt`, `api-matrix.json`, `payload-redacted.json`, `ui-1440.png`, `ui-390.png`, `tests.log`, `ast-audit.json`).
- Больше ничего. Ни продукта, ни тестов, ни `requirements-map.json`, ни `plans/progress_scope.json`, ни `plans/workflow_state.md`.

### 2.3. Зависимости и порядок

1. **SHA.** Прогон привязывается к фактическому HEAD на момент старта и перепроверяется в конце; ожидаемо `ffdc6eadf`, либо tip 2.58.252, если он выкатится раньше.
2. **Окно.** Не запускать во время выкладки 2.58.252 (смена SHA/рестарт посреди прогона). Если 2.58.252 уже выложен — строки prompt-readback (`SD1-AC-11`, `SD1-D7-01` readback-плечо, `SD1-D6-12` `deployed_sha`) снимать только на нём: M1-C меняет `services/prompt_readback.py` (2 строки) и `services/capability_registry.py` (+7).
3. **SSH.** Дисциплина fail2ban из `AGENTS.md`: один recon + один основной прогон, без параллельных коннектов; статус сервиса — через HTTP `/healthz`.
4. **Независимое ревью.** Артефакт читает Reviewer (read-only, без правок) до любой привязки строк.

### 2.4. Release shape

Релиза нет: продуктовый код не меняется, DDL нет, флагов нет. Выпуск = один evidence-каталог + независимый read-only review. Статусы строк и `candidate_commit`/`deployed_commit` карты обновляет Orchestrator/PM после review отдельным шагом; сам эпос остаётся `delivered_awaiting_evidence` до закрытия живых строк.

### 2.5. Test plan (дискриминирующие проверки, не «зелёный CI»)

1. **Identity (обязательно первым):** `git rev-parse HEAD`, `.deploy/release.json`, `/healthz` — все три совпадают; `deployed_sha == checkout_sha`, `dirty=false`. Расхождение = стоп, не «почти совпало».
2. **Выложенный билд:** `pytest tests/test_diagnostic_policy.py tests/test_prompt_readback.py tests/test_checkup_contract.py tests/test_self_diag_golden.py tests/test_webapp_access_matrix_read.py tests/test_deploy_identity.py tests/test_checkup_handlers.py -q` на checkout выложенного SHA; зафиксировать число passed и полный вывод падений. Тяжёлый прогон — transient с ограниченным lifecycle и очисткой временных файлов (P0-PROD-DISK-01).
3. **Матрица API (негативные кейсы обязательны):** нет initData → 401; битая подпись → 401; просроченный `auth_date` → 401; чужой `chat_id` → 403/deny; member → только public-снимок. Проверка, которая не умеет падать, доказательством не считается.
4. **Secret-scan payload:** `bot_token|Authorization|Bearer|api_key|-----BEGIN|RANDOM_IBM_CRN` — ноль вхождений в реальном ответе (включая тексты ошибок и `storage_text`).
5. **AST/инвентарь:** `DENIED_ARGUMENT_KEYS` покрывает command/shell/sql/path/url/dsn/token; в `source_reader` нет `subprocess/os.system/exec`; один collector и один tool-loop на выложенном SHA.
6. **UI:** Playwright + реальный Chrome (1440×900, 390×844); assert по DOM: `deployed_sha`, PID, uptime, строки источников, `missing_evidence`; ни одного защищённого значения; ни одного POST/сохранения.
7. **Промпт:** hash `prompts.checkup_system_prompt` до/после прогона идентичен, ревизия и история не выросли.
8. **Discriminating-подтверждение:** одна намеренно испорченная копия ответа (в памяти/локальном файле, не на проде), где `deployed_sha` подменён, должна ломать проверку identity — иначе проверка тавтологична.

### 2.6. Что НЕ трогать

`prompts.checkup_system_prompt` и его factory-ревизию/историю; стиль и характер чекапа; пользовательские `bot_settings` и чатовые override; `services/system_logs_fetcher.py`; любые записи в БД (только read-only SQL); сохранения в UI «Доступы»; рестарт сервиса; git-записи; файлы активного лейна 2.58.252.

## 3. Уже выполнено на выложенном коде (закрывается привязкой, не работой)

Проверено сейчас по дереву `ffdc6eadf`, нужен только записанный результат прогона:

| Строка | Факт на выложенном SHA | Чего не хватает для привязки |
|---|---|---|
| `SD1-GRAL-04` | `module_registry.py:722` `"flags.checkup_enabled": True`; `config/settings.py:533` `_env_bool("CHECKUP_ENABLED", True)`; `param_catalog.py:1757` — заводское включение | чтение effective-state прода (digest `bot_settings`, список override) |
| `SD1-D6-03` | `services/prompt_readback.py` байт-в-байт равен принятому `d20a7f73` | hash промпта в проде + отметка, что выкладка не создала ревизию |
| `SD1-AC-21` | `runtime_probes.py:150-156` — закрытый `DENIED_ARGUMENT_KEYS`; `source_reader` без `subprocess` | записанный AST-прогон и негативный тест аргументов |
| `SD1-D7-01` | тесты редактирования секретов присутствуют и не менялись с приёмки | прогон этих тестов на выложенном SHA + secret-scan payload |
| `SD1-D2-32` / `AMX-01` | UI-подраздел «Самодиагностика» и `/api/access/diagnostic_policy*` есть в проде (`web/index.html:917-965`, `web/app.js:7839-7849`) | рендер и снимок без защищённых данных |

Формат evidence — как в `binding_2026_11_20_cl02`: `path` + `sha256` файла артефакта + SHA кандидата + вердикт независимого ревью. Без этого строка не переводится в VERIFIED.

## 4. Заблокированные кандидаты и точная причина

| Группа | Строки | Точная причина |
|---|---|---|
| Живой Telegram-пользователь | `AC-01`, `AC-02`, `AC-09` (стилевая часть), `AC-10`, `AC-12`, `AC-13`, `AC-14` (живая часть), `AC-03`, `AC-17`, `D6-02`, `D6-04`, `D6-06`, `D7-02`, `D7-03`, `D5-05`, `AMX-08`, `COR-LIVE-TELEGRAM`, `SEM-08`, `AC-24` | у агентов нет пользовательской Telegram-сессии: бот не может писать боту, а проверка требует реального входящего сообщения и `getChatMember` по живому администратору. Техническая недоступность, не обязанность владельца. Разблокирует появление реального пользовательского входа (агентский user-harness) — сейчас его в репозитории нет. |
| Переживание рестарта | `AMX-06` (часть) | проверка «настройки сохраняются и переживают рестарт» требует рестарта прод-сервиса; делать его вне штатного деплоя нельзя. Снимается на ближайшем штатном рестарте. |
| Нет источника данных | `D6-19`, `D6-20` | код отдаёт `available=false`: golden eval не публикуется (`reason: golden_set_d7`), временного ряда для queue/DB/WAL нет (`no_time_series_store`). Доказательствами не закрывается — нужен ограниченный продуктовый срез (см. §5). |

## 5. Открытый разрыв, который нельзя выдать за evidence: `SD1-D6-19`, `SD1-D6-20`

Требование владельца (source lines 377-378) конкретное: аналитика показывает false-diagnosis в golden eval, число проверок кода против неправильного SHA, рост очередей/DB-WAL/места во времени с разделением процессов. Сейчас вместо этого — честные `null`/`available=false`.

Предлагаемый ограниченный срез (после освобождения `web/app.js`/`web/index.html` от M1-C):

- `SD1-D6-19`: golden eval уже существует как набор из 37 кейсов (`tests/test_self_diag_golden.py`), но его результат не публикуется. Минимальное решение — не новый стор и не LLM в запросе: прогон golden-набора испускает события в существующий поток диагностических событий (его уже читает `_self_diag_event_rows`), аналитика агрегирует их; счётчик проверок «код против неправильного SHA» — из уже существующих `read_source_*` событий. Требуется решение Architect по источнику и по форме события.
- `SD1-D6-20`: derived-samples из существующих фактов (размер БД + WAL, свободное место, длина очередей) с явной базой `since`, без нового time-series стора и без фонового демона.

Это единственный **продуктовый** остаток эпика; всё прочее — доказательства. Он не должен маскироваться под «ждём live-события».

## 6. Дубли с новым решением по тексту промптов и единым предикатом прав

1. **`services/prompt_text.py` (M1-C) — канон доступа к тексту. Никакого второго гейта не вводить.** `services/prompt_readback.py` — легальный владелец текста: M1-C уже перевёл его на `pr._effective_prompt_raw()` / `pr._factory_text_raw()` (diff `964fdf9a → e19ac860`, 2 строки). Любая новая поверхность эпика, которая рендерит текст промпта, обязана идти через `guard_view`/`guard_edit` и маппить `PromptTextDenied` → 403 (как это уже делает `services/capability_registry.py:1046-1047`), а не проверять права сама.
2. **Единый предикат.** `services/chat_access.is_global_admin` делегирует `services/roles.is_effective_global_admin_role` — это бот-сторона канона. `services/diagnostic_policy.resolve_actor` уже делегирует через `roles.access_for(...).is_global_admin` и не должен приобретать собственную проверку админа. Замечено (не дефект, к сведению): `services/roles.py:265` повторяет выражение предиката вместо вызова `is_effective_global_admin_role`; сегодня эквивалентно (легаси-имя `admin` обрабатывает `role_type_of`, строка 75), но любая правка этого места должна делегировать канону, а не заводить третью формулу.
3. **Матрица возможностей ≠ второй ACL.** `services/access.normalize_diag_matrix` + `bot_settings` — матрица категорий по ролям `user`/`local_admin`/`project_owner`; роли остаются производными от ACL. UI «Доступы → Самодиагностика» обязан показывать эффективные права, не пересчитывая их собственной логикой.
4. **Не переоткрывать решённое M1-C.** `SD1-D5-05`/`SD1-AC-11`/`AC-12`/`AC-13` в части «откуда берётся текст» уже reconciled с `prompt_text`; проверять нужно поведение (кому выдаётся), а не добавлять новый слой.

## 7. Ближайшее реальное действие

1. Дождаться подтверждённой identity 2.58.252 (или явно зафиксировать `ffdc6eadf` как SHA прогона), затем одним read-only прогоном выполнить §2.5.
2. Независимый read-only review артефакта; затем Orchestrator/PM привязывает закрытые строки и обновляет `candidate_commit`/`deployed_commit` карты (сейчас карта всё ещё 2.58.199).
3. `SD1-D6-19`/`SD1-D6-20` — отдельный ограниченный срез по §5, после того как M1-C отпустит `web/app.js`/`web/index.html`.
4. Живые Telegram-строки — остаются `READY_FOR_LIVE` с записанной технической причиной; DONE эпика не объявляется.
