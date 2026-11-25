# MODEL-SWAP-01..05 — независимое ревью r1 (Reviewer)

- **Candidate:** branch `feat/model-swap-2026-11-25`, tip `4aec98f136b0f0e11d3644c4d80e527dd4cf7adc`
  (code `ba761b74e`; implementation `3e079d26e`, dim alignment `ba761b74e`, evidence `88193c7af`),
  base `5621bda8d` (2.58.244). Worktree
  `WorkspaceData/worktrees/.../embed-identity-compat-d6cc6810a47c-79894eae`.
- **Contract:** owner `plans/owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md` §2
  (sha256 `6631186c…`); rows `MODEL-SWAP-01..05`
  (`plans/features/embed-identity-compat/requirements-map.json`, `additional_requirements`;
  `blocked_by: SIMPL-07` = VERIFIED); slice `MODEL-SWAP` (`slice-graph.json`);
  design inputs `evidence/audit-2026-11-24.md`, `evidence/audit-2026-11-25-embedding-paths.md`;
  builder evidence `evidence/model-swap/implementation-2026-11-25.md` (в ветке).
- **Mode:** read-only по продукту/тестам/планам; всё исполнение — в candidate-worktree.
  Выполнены: новый файл, focused-набор, 4 мутации (все откатаны `git checkout --`,
  финальный `git status --porcelain` пуст), 4 независимых probe (временные, удалены),
  Playwright-прогон и Browser Use по реальному Chrome. Коммитов не делал.

```json
{
  "verdict": "NEEDS_FIXES",
  "candidate": "4aec98f136b0f0e11d3644c4d80e527dd4cf7adc",
  "code_candidate": "ba761b74e",
  "base": "5621bda8d",
  "slice": "MODEL-SWAP",
  "rows": ["MODEL-SWAP-01", "MODEL-SWAP-02", "MODEL-SWAP-03", "MODEL-SWAP-04", "MODEL-SWAP-05"],
  "row_verdicts": {
    "MODEL-SWAP-01": "PASS",
    "MODEL-SWAP-02": "PASS (copy defect F3; target-dim gap F2)",
    "MODEL-SWAP-03": "FAIL (F1 recovery, F2 target dimension)",
    "MODEL-SWAP-04": "PASS",
    "MODEL-SWAP-05": "PARTIAL (all-targets gate verified; source-fp guard over-strict = F1)"
  },
  "blocking_findings": ["MS-R1-F1", "MS-R1-F2"],
  "nonblocking_findings": ["MS-R1-F3", "MS-R1-F4"],
  "backlog_findings": ["MS-R1-B1", "MS-R1-B2", "MS-R1-B3"],
  "tests_new_file": {"total": 13, "passed": 13},
  "tests_focused": {"total": 268, "passed": 268},
  "base_red": {"verified_structurally": true, "note": "base lacks start_model_swap and data-embed-swap-warning; RED run not repeated (file added by candidate)"},
  "mutations": 4,
  "mutations_killed": 4,
  "mutations_survived": 0,
  "independent_probes": 4,
  "ddl_new_objects": 0,
  "new_flags": 0,
  "new_stores": 0,
  "write_scope_violations": 0,
  "ui_surface_changed": true,
  "ui_playwright_real_assertions": true,
  "ui_browser_use": "real Chrome 157, 1440x900 + 390x844, local web/ + stubbed /api",
  "live_required_pending": ["real embedding-model change (owner forbids now): MODEL-SWAP-03/04/05 final live proof"]
}
```

## 1. Вердикт по строкам

| Row | Вердикт | Доказательство (тест / строка) | Что проверено лично |
|---|---|---|---|
| MODEL-SWAP-01 | **PASS** | `test_model_swap_01_provider_only_no_generation` (`tests/test_embed_model_swap_ux.py:197`), `test_model_swap_01_canonical_model_name_is_same_space` (`:216`), UI provider-only (`:699-727`); `graphrag_rebuild.py:1402-1420` (canonical MSI + same-space early return без регистрации), `embedding_control_plane.py:3047` (`model_space_identity` без provider/endpoint), `:3576` (`_canonical_model_name`) | Provider/key/URL-only изменение не входит в flow: `start`/`preview` возвращают `required=False`, новых строк поколений нет (row-count = 1 до/после), UI не вызывает preview и сохраняет обычным POST. Канонические имена (`google/models/...`) — то же пространство. Ограничение: смена URL **после** подтверждения смены модели ломает rebuild — это F1 (строки 03/05), а не 01. |
| MODEL-SWAP-02 | **PASS (F3)** | `test_model_swap_02_warning_names_old_and_new` (`:231`), `test_model_swap_02_dimension_only_requires_rebuild` (`:252`); preview `web/api/memory_agi.py:637-692`; UI warning `web/index.html:5713-5738`, `app.js:30518-30544` (+ generic `:32583-32600`) | Preview возвращает `old_model/new_model/reason`, до подтверждения поколений нет, UI показывает панель в «Модели и подключения» и **не** пишет конфиг (`config_posts == 0` до confirm, проверено Playwright и в реальном Chrome). Дефекты копирайта: `F3` (пропуск пробела, «8 изм. → 8 изм.» при равной размерности) и **F2**: при смене модели `new_dims` = текущая размерность (`app.js:30347`), панель подтверждения не содержит поля размерности. |
| MODEL-SWAP-03 | **FAIL (F1, F2)** | `test_model_swap_03_04_05_full_flow` (`:267`), `..._resume_after_restart_from_checkpoint` (`:352`), `..._cancel_keeps_old_index` (`:398`), `..._crash_after_ready_finalized_by_tick` (`:419`); `graphrag_rebuild.py:1699-2110` (run_job/checkpoint), `:1501-1607` (state), `:1610-1676` (cancel/resume), `memory_agi.py:695-800` | Прогресс/processed/total/errors/state и resume-after-restart (checkpoint `last_id`) работают; cancel оставляет старый ACTIVE; crash после ready добивается тиком; бот не блокируется. Но: (а) provider/URL-правка во время сборки даёт ложный `source_identity_changed`, состояние `failed` без кнопки «Отменить», а `resume` переводит в `queued` и сборка больше не планируется (**F1**); (б) для модели с другой длиной вектора подтверждение не может передать новую размерность — rebuild обречён (**F2**, probe P4). |
| MODEL-SWAP-04 | **PASS** | `test_model_swap_03_04_05_full_flow` (`:286-297`: config cache пуст, ACTIVE старого поколения, `_index_generation_ok == True`, live-векторы `[0.5]*8`); state `old_index_serving`/`fallback_channels` (`graphrag_rebuild.py:1586-1607`, `memory_agi.py:695-737`) | Пока идёт сборка, effective-конфиг не меняется, live-таблица и векторы не трогаются; мой двухцелевой probe P1 подтвердил это и на двух индексах. Fallback-каналы — текст панели; `old_model_available` выводится из конфигурации, не из live-probe (residual 4, BACKLOG). |
| MODEL-SWAP-05 | **PARTIAL (F1)** | `test_model_swap_03_04_05_full_flow` (`:304-320`), `test_model_swap_05_source_change_during_build_never_activates` (`:324`), `test_model_swap_05_dimension_change_switches_ddl` (`:454`); `graphrag_rebuild.py:889-969` (guard), `:1142-1194` (`_activate` swap), `:1277-1363` (`_finalize`), `:2577-2647`, `:2727-2737` | Смешивания нет: новые векторы только в shadow; live-swap и конфиг — после готовности; факты (`graph_facts`/`smart_archive_facts`) не меняются. Мой probe P1 (два непустых индекса) доказал: при готовности только `graph_facts_vec` ACTIVE обоих и конфиг остаются старыми, переключение происходит лишь после готовности обоих. Но source-guard сравнивает provider-inclusive `embedding_identity_fingerprint`, а не канонический MSI (**F1**), поэтому provider/URL-правка во время сборки ошибочно считается сменой пространства. Юнит-тестов на два целевых индекса нет (MS-R1-B3). |

## 2. Reuse / Δ-схема / write scope

Проверено лично по диффу `5621bda8d..ba761b74e` (7 файлов, +2077/-40):

- **Переиспользовано, не дублировано:** `mca_embedding_index_generations` + существующая машина
  статусов (`building → building_target → catching_up → ready → active`), `register_embedding_target_generation`,
  `_ensure_job`/`task_jobs` (checkpoint, heartbeat, `_job_cas`, `RebuildLease`), `_create_shadow`/`_validate`/`_activate`,
  resume-тик (`maybe_schedule_rebuilds` + `start_resume_ticker`), `_source_empty/_source_total`, `ConfigCache.set_many`,
  `model_space_identity`, `EmbeddingExecutor`.
- **Единственный durable-маркер:** `config_revision = "model_swap:<source_fp>"` на существующей строке
  поколения (`graphrag_rebuild.py:169-183, 1422-1454`); `parse_admission` на таком значении возвращает `None`
  (не ломает compat: после активации строка `active` с fingerprint текущего конфига → `compatible`).
- **Новое, минимальное:** swap-ветка в `maybe_schedule_rebuilds`, `model_override` в
  `EmbeddingExecutor.embed`/`execute_embed` (используется только rebuild'ом смены), `_finalize_model_swap`,
  три control/read-only endpoint'а (+preview), панель warning/progress. Флагов и настроек не добавлено.
- **DDL = 0:** в диффе нет `CREATE TABLE`/`ALTER TABLE`/миграций (только существующий shadow-DDL механизм);
  новых таблиц/колонок/хранилищ нет.
- **Write scope:** все 7 файлов входят в `MODEL-SWAP.write_scope`; нарушений нет.

## 3. Воспроизведённые прогоны

Окружение: глобальный Python 3.12 (`C:\Users\main\AppData\Local\Python\bin\python.exe`), `PYTHONPATH=<worktree>`,
`-p no:cacheprovider`.

| Набор | Результат |
|---|---|
| `tests/test_embed_model_swap_ux.py` | **13 passed** (15.6 s) |
| focused: `test_graphrag_identity_reindex`, `test_embed_simplify_2026_11_24`, `test_embed_identity_compat_restart_legacy`, `test_p0_embed_admission_msi`, `test_p0_embed_503_failover`, `test_embed_identity_compat`, `test_asap6_embedding_generations`, `test_summary_memory`, `test_embedding_control_plane_asap4`, `test_webapp_memory_overview_api` | **268 passed** (45.9 s) |
| Base `5621bda8d` | `start_model_swap` отсутствует; `data-embed-swap-warning` отсутствует → RED-утверждение Builder структурно верно (файл добавлен кандидатом, повторный RED-прогон не делал) |
| `git status --porcelain` после всех мутаций и откатов | пусто |

## 4. Независимые проверки (probes)

Все probe — отдельные временные скрипты, реальные `DatabaseService` + sqlite-vec, детерминированные
fake-embedding'и (как в тестах); после — удалены.

- **P1 — двухцелевой gate готовности.** `graph_facts` 4 факта + `smart_archive_facts` 3 факта, оба индекса
  с ACTIVE старого пространства. `start_model_swap` → обе строки `queued`. После `run_job(graph_facts_vec)`:
  ACTIVE обоих = `gemini-embedding-001`, конфиг не изменён (`None`), строка graph = `ready`.
  После `run_job(smart_archive)`: ACTIVE обоих = `text-embedding-3-large`, конфиг = новый, state `active`.
  → «переключение только после готовности ВСЕХ» реально работает (не только по коду).
- **P2 — прямой `POST /api/config` во время сборки.** После старта swap конфиг переключён на новую модель
  (в обход UI). `run_job` → job `failed/source_identity_changed`, строка `building`; тик: state `failed`,
  ACTIVE = старая модель, конфиг = новая, live-векторы старые, `can_cancel=False`. → несогласованное
  пространство «запросы новой моделью по старому индексу» + тупик без кнопки отмены (BACKLOG B1).
- **P3 — provider/URL-правка во время сборки (UI это разрешает).** `models.embedding_base_url` изменён на
  другой host при той же модели/размерности: `run_job` → `failed/source_identity_changed` (пространство
  НЕ менялось), ACTIVE старый, state `failed`, `can_cancel=False`, `can_resume=True`; `resume_model_swap`
  → job `queued`, но тик больше не планирует сборку (`source_fp != current_fp`), т.е. resume — no-op.
  → **F1**.
- **P4 — смена модели на модель с другой длиной вектора без явного `dim`.** `start_model_swap(model=NEW, dims=None)`
  → `new_dims=8` (старая), executor возвращает 4-мерные векторы → `sqlite3.OperationalError: Dimension mismatch
  ... Expected 8 dimensions but received 4`; сборка не активируется, job уходит в повтор, конфиг старый.
  → **F2** (подтверждение не может передать целевую размерность).

## 5. Мутации (все откатаны; дерево чистое)

| # | Мутация | Результат | Кем убита |
|---|---|---|---|
| M1 | `_finalize_model_swap`: `if status not in allowed: return False` → `continue` (конфиг переключается до готовности) | **KILLED**, 5 failed | `test_model_swap_03_resume_after_restart_from_checkpoint`, `..._crash_after_ready_finalized_by_tick`, `..._05_dimension_change_switches_ddl`, +2 (тик вызывает finalize при `building`-строках) |
| M2 | provider-only входит в flow: `if same_space` отключён + target_fp принудительно иной | **KILLED**, 8 failed | `test_model_swap_01_provider_only_no_generation`, `..._01_canonical...`, `..._03_04_05_full_flow`, `..._05_source_change...`, `..._03_resume...`, `..._03_cancel...`, `..._03_crash...`, `..._05_dimension...` |
| M3 | `cancel_model_swap` не переводит job в `cancelled` | **KILLED**, 1 failed | `test_model_swap_03_cancel_keeps_old_index` |
| M4 | `_validate` не проверяет `source_fp == current_fp` | **KILLED**, 1 failed | `test_model_swap_05_source_change_during_build_never_activates` (activation отбивается `_activate` → `activation_failed` ≠ `source_identity_changed`) |

После откатов: `git status --porcelain` пуст, 13 passed повторно.

## 6. Findings

### MS-R1-F1 — IN_SCOPE, blocking, High
**Provider/URL-правка во время фоновой перестройки ошибочно трактуется как смена пространства и делает
смену модели невосстановимой из UI.**

- **Где:** `graphrag_rebuild.py:1410` (`source_fp = sm.embedding_identity_fingerprint()` — provider + endpoint),
  `:908-915` (`source_fp != current_fp` → `source_identity_changed`), `:2630-2633` (тик не планирует сборку при
  расхождении), `:1545-1546`/`:1601-1602` (`can_cancel=False` для `failed`), `:1653-1676` (resume).
- **Repro:** probe P3; в UI — открыть «Модели и подключения» во время rebuild, сохранить новый «Адрес сервера»
  (это разрешено и не является сменой пространства по §1), затем `run_job`/тик.
- **Expected (owner §1, §2; MODEL-SWAP-01/03/05):** смена API-провайдера/адреса при той же модели и
  параметрах не является сменой embedding-space и не должна прерывать подтверждённую перестройку.
  Если сборка всё же прервана — состояние должно быть отменяемым, а resume — рабочим.
- **Actual:** job `failed/source_identity_changed`; строка `building`; state `failed` с `can_resume=True`,
  `can_cancel=False`; resume переводит job в `queued`, но тик не запускает его (source_fp не совпадает),
  панель показывает «Ожидает запуска». Выход: откатить адрес (неочевидно) или Resume → Cancel (два шага).
- **Почему blocking:** это ровно тот класс «собственные защитные механизмы мешают работе памяти», который
  owner §1/§2 требует устранить; путь достижим штатным UI-действием и ломает «безопасное продолжение»
  (MODEL-SWAP-03) и «переключение после готовности» (05).
- **Минимальное исправление:** сравнивать source-guard по каноническому MSI (`model+dims+preprocessing`,
  существующий `model_space_identity`), а не по provider-inclusive fp; либо хранить в маркере MSI-source
  и проверять его. Для `failed`-состояния разрешить Cancel (и не показывать бесполезный Resume, либо
  сделать resume реально возобновляющим при совпадении MSI).

### MS-R1-F2 — IN_SCOPE, blocking, High
**Подтверждение смены модели не может передать целевую размерность; реальная смена на модель с другой
длиной вектора не завершается из UI, а предупреждение показывает старую размерность как новую.**

- **Где:** `app.js:30344-30359` (`newDims = dimItem ? ... : oldDims`), `:30411-30426` (confirm отправляет
  `{model, dim: w.new_dims}`); `index.html:5719-5726` (в панели только вывод old/new dims, поля нет);
  `memory_agi.py:637-692` (`new_dims = int(dim or old_dims or 0)`); `graphrag_rebuild.py:1401-1416`
  (`target_dims = dims or old_dims`).
- **Repro:** probe P4: `start_model_swap(model=NEW, dims=None)` при старой размерности 8 и модели, возвращающей
  4 → `Dimension mismatch ... Expected 8 ... received 4`, активации нет; в UI пользователь не может ввести 4.
- **Expected (owner §2; MODEL-SWAP-02/03):** нормальный сценарий смены модели — включая модель с иной
  длиной вектора: панель должна позволять задать/определить новую размерность (например, лёгкая
  функциональная проба одной строкой, как разрешает §1, или явное поле), и показывать реальную новую
  размерность, а не текущую.
- **Actual:** при смене только модели подтверждение несёт текущую размерность; панель пишет «станет: X (8 изм.)», хотя модель
  вернёт 4/1536/3072; сборка обречена, ошибка видна только техническим кодом.
- **Почему blocking:** это основной будущий сценарий, ради которого делается слайс; residual Builder №3
  («set `models.embedding_dim` in the same confirmation») нереализуем — в confirmation нет такого поля,
  а отдельная правка размерности перестраивает индекс старой моделью.
- **Минимальное исправление:** поле «Новая размерность» в панели подтверждения (prefill текущей, валидация >0),
  передача его в `start`, отображение в «станет»; либо серверная проба целевой модели в preview/start,
  когда `dim` не задан явно. Плюс тест: смена модели с `dim != old_dims` доходит до `active`.

### MS-R1-F3 — IN_SCOPE, non-blocking, Low (копирайт)
`index.html:5719-5726` и `:6494-6501`: `<b>{{ model }}</b>` и `<span>({{ dims }} изм.)</span>` рендерятся без
пробела → «gemini-embedding-001(8 изм.)» (видно в Chrome на 1440 и 390). Там же при равной размерности
причина звучит как «старые векторы (8 измерений) несовместимы с новыми (8)» — технически верно, но
противоречиво для пользователя. Исправить в том же корректирующем наборе; отдельным блокером не считаю.

### MS-R1-F4 — IN_SCOPE, non-blocking, Low (UX)
`index.html:5761-5766` (и `:6537-6541`): ошибки панели печатают сырой `reason_code` (`source_identity_changed`,
`knn_dim_mismatch`). Заменить на человекочитаемые формулировки (в духе §5: без служебных кодов на экране).

### Backlog
- **MS-R1-B1 (BACKLOG_ONLY):** прямой `POST /api/config` во время активной смены (в обход UI) оставляет
  строку `building`, а «последняя» строка поколения может перестать быть swap-строкой — панель/тик теряют
  смену (probe P2). Серверный 409 на смену модели при активном swap — вне write-scope слайса; оформить
  отдельной задачей (state-aware guard/cancel), не блокирует этот слайс после F1/F2.
- **MS-R1-B2 (BACKLOG_ONLY):** `_apply_swap_config` (`graphrag_rebuild.py:1253-1274`) считает успехом
  `ConfigCache.set_many`, которая при отсутствии PG-пула пишет только в память и не бросает; после рестарта
  в этом окне возможен «новый live + старый конфиг» до следующего тика (самовосстанавливается). Добавить
  проверку `pg_available`/read-after-write.
- **MS-R1-B3 (BACKLOG_ONLY, тест-гэп):** в `test_embed_model_swap_ux.py` нет двухцелевого сценария
  (оба индекса непустые); all-targets gate проверен только моим probe P1. Добавить тест на «один ready, второй
  building → конфиг/ACTIVE не меняются» (дешёво, закрывает будущие регрессии).
- **MS-R1-B4 (BACKLOG_ONLY):** узкая гонка `cancel` между активацией первого индекса и `_apply_swap_config`
  в `_finalize_model_swap`; окно — одна await-точка, практически маловероятно.

## 7. Классификация residuals Builder

| # | Residual | Классификация | Комментарий |
|---|---|---|---|
| 1 | Реальная смена модели/rebuild не выполнялась (owner §2 запрещает) | **accepted-RFL** | Допустимо для release preparation: runtime-механика проверена на реальном state machine/БД с детерминированными векторами. Финальный VERIFIED для 03/04/05 — только при первой реальной смене модели; это делают агенты, не owner. |
| 2 | Прямой `POST /api/config` обходит UI (legacy-путь) | **accepted-RFL для 409 (вне scope) + BACKLOG B1** | Сам обход не блокирует слайс; но последствие (P2: старая live-таблица + новый конфиг, тупик) должно закрываться state-aware guard/cancel отдельной задачей. После F1 кнопка Cancel обязана быть доступна и в `failed`. |
| 3 | Другая размерность требует явного `models.embedding_dim` | **ОТКЛОНЁН как сформулирован → F2 (blocking)** | «В том же confirmation» невозможно: поля нет, а отдельная правка размерности перестраивает старую модель. |
| 4 | `old_model_available` по конфигу, не live-probe | **accepted-RFL / BACKLOG** | Текст панели — совещательный; реальная деградация идёт существующими каналами. Live-probe — отдельное улучшение. |
| 5 | Нужен `EMBED_CONTROL_PLANE_ENABLED=ON` | **accepted** | Дефолт ON (`config/settings.py:937-938`), прод-дефолт; при OFF job падает безопасно, старый индекс жив. |
| 6 | Нет DDL/флага | **подтверждено** | Дифф: 0 `CREATE/ALTER`, 0 новых флагов; 7 файлов. |

## 8. UI-проверка (оба слоя)

- **Playwright (в наборе, реальные утверждения):** `tests/test_embed_model_swap_ux.py:530-736` — реальные
  `web/index.html` + `web/app.js`, route-стаб API. Проверяет: warning появляется и называет обе модели,
  `config_posts == 0` до confirm, confirm → progress, «123 из 500», `data-embed-swap-state == building`,
  `documentElement.scrollWidth <= innerWidth + 1`, `console errors == []` на 1440×900 и 390×844;
  provider-only — warning отсутствует, `preview == 0`, `config_posts >= 1`. Это не тавтология: селекторы,
  тексты и счётчики запросов реальные. Ограничение: API замокан (не доказывает серверные маршруты и БД);
  mobile-сценарий проверяет progress, но не warning; сам backend-маршрут проверен мной отдельно
  (5 route'ов зарегистрированы: GET preview/state, POST start/cancel/resume).
- **Browser Use (независимый визуальный слой):** реальный Chrome 157.0.8103.79, локальный статический
  `web/` + тот же стаб `/api`, 1440×900 и 390×844. Warning и progress рендерятся, иерархия и читаемость
  нормальные, кнопки доступны, горизонтального overflow нет (`scrollWidth == innerWidth`: 1403/1418 на desktop,
  390/390 на mobile), длинные имена моделей переносятся, панель не перекрывает поля. Найдено: F3 (нет пробела
  перед «(8 изм.)»), F4 (сырые коды). Ограничение: стаб API, не реальный backend (backend проверен probe'ами).

## 9. Условие выпуска

1. Исправить **F1** (source-guard по каноническому пространству; отменяемое `failed`-состояние; resume либо
   работает, либо не показывается) и **F2** (целевая размерность в подтверждении/пробе; warning не выдаёт
   старую размерность за новую). Желательно в том же наборе — F3/F4.
2. Повторное ревью — только дельта исправлений + затронутые инварианты (не весь слайс).
3. После исправлений слайс можно готовить к штатному релизу (обычные гейты, без отдельного разрешения owner).
4. Первая **реальная** смена модели остаётся future-proof для 03/04/05: её выполняют и проверяют агенты
   (warning → confirm → progress/restart/cancel → old index serving → атомарное переключение); до этого
   строки 03/04/05 — `delivered_awaiting_evidence`, не VERIFIED. Owner не назначается на QA.
