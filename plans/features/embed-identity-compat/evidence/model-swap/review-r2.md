# MODEL-SWAP-01..05 — независимое ревью r2 (Reviewer, дельта корректива F1–F4)

- **Candidate:** ветка `feat/model-swap-2026-11-25`, tip `f2a4b64267917b80ffab44d467290fd23a52fd2a`
  (docs-коммит; product tree идентичен `21da28821feab5aceaa8ea508e361ff82d698b5c` —
  проверено `git rev-parse 21da28821:tests/... == hash рабочего файла`), база `5621bda8d` (2.58.244).
  Предыдущее ревью r1: tip `4aec98f13` (NEEDS_FIXES), артефакт
  `evidence/model-swap/review-r1.md` (sha256 `fdc8f6ee…`).
- **Worktree:** `WorkspaceData/worktrees/.../embed-identity-compat-d6cc6810a47c-79894eae`,
  после всех прогонов/мутаций: `git status --porcelain` пуст, HEAD `f2a4b6426`, ветка та же.
- **Контракт:** owner `plans/owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md` §1/§2
  (sha256 `6631186c…`, перечитан), строки `MODEL-SWAP-01..05`
  (`requirements-map.json`, `additional_requirements`, `blocked_by: SIMPL-07` = VERIFIED),
  слайс `MODEL-SWAP` (`slice-graph.json`), Builder evidence
  `evidence/model-swap/implementation-2026-11-25.md` (коммит `f2a4b6426`).
- **Дельта ревью:** только `4aec98f13..21da28821` (5 файлов, +655/−83): `services/graphrag_rebuild.py`,
  `web/api/memory_agi.py`, `web/app.js`, `web/index.html`, `tests/test_embed_model_swap_ux.py`
  (0 `CREATE`/`ALTER`). Прошлое доказательство r1 переиспользовано для неизменённых частей.

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "f2a4b64267917b80ffab44d467290fd23a52fd2a",
  "code_candidate": "21da28821feab5aceaa8ea508e361ff82d698b5c",
  "base": "5621bda8d",
  "slice": "MODEL-SWAP",
  "rows": ["MODEL-SWAP-01", "MODEL-SWAP-02", "MODEL-SWAP-03", "MODEL-SWAP-04", "MODEL-SWAP-05"],
  "row_verdicts": {
    "MODEL-SWAP-01": "PASS",
    "MODEL-SWAP-02": "PASS",
    "MODEL-SWAP-03": "PASS",
    "MODEL-SWAP-04": "PASS",
    "MODEL-SWAP-05": "PASS"
  },
  "blocking_findings": [],
  "nonblocking_findings": ["MS-R2-N1", "MS-R2-N2"],
  "backlog_findings": ["MS-R2-B1", "MS-R2-B2", "MS-R1-B1", "MS-R1-B2", "MS-R1-B3", "MS-R1-B4"],
  "resolved_previous_findings": ["MS-R1-F1", "MS-R1-F2", "MS-R1-F3", "MS-R1-F4"],
  "tests_new_file": {"total": 19, "passed": 19},
  "tests_focused": {"total": 268, "passed": 268},
  "base_red": {
    "corrective_tests_on_parent_4aec98f13": {"total": 6, "failed": 6,
      "reasons": ["failed != activated (provider drift ломал rebuild)",
                  "source_identity_changed != source_space_changed",
                  "can_cancel False для failed",
                  "start без размерности не блокировался",
                  "AttributeError _probe_target_dimension (2 теста)"]},
    "new_file_on_base_5621bda8d": "не повторял: файл и API добавлены кандидатом (r1 зафиксировал 13 failed структурно)"
  },
  "mutations": 4,
  "mutations_killed": 4,
  "mutations_survived": 0,
  "independent_probes": 8,
  "ddl_new_objects": 0,
  "new_flags": 0,
  "new_stores": 0,
  "write_scope_violations": 0,
  "ui_surface_changed": true,
  "ui_playwright_real_assertions": true,
  "ui_browser_use": "real Chrome 157.0.8103.79, 1440x900 + 390x844, probe-success и probe-failure состояния",
  "live_required_pending": [
    "MODEL-SWAP-01/02: preprod live (live_required=true) — первая реальная смена модели/подключения на preprod",
    "MODEL-SWAP-03/04/05: postdeploy live proof первой реальной смены модели (выполняют агенты, не owner); до этого delivered_awaiting_evidence, не VERIFIED"
  ],
  "reviewer_session": "ses_def0673f6ffexiKu658xKuyWTR"
}
```

## 1. Закрытие блокирующих находок r1

### MS-R1-F1 — **RESOLVED**
- **Что читал лично:** `graphrag_rebuild.py` — `_swap_source_space`/`_swap_info` (`:180-202`),
  `_configured_space_identity` (`:205-226`, `model_space_identity(model, dimension)` из hot-config с
  fallback на `memory._vec_dim`/`dims`), `_validate` (`:931-947`, критерий `source_space_current`,
  `reason_code=source_space_changed`, provider-inclusive fingerprint в swap-ветке больше не используется),
  `_activate` (`:1185-1200`, повторная сверка MSI внутри транзакции), `start_model_swap` (`:1454-1466`,
  маркер `model_swap:<source_msi>`), `model_swap_state` (`:1598-1608`, `can_cancel` включает `failed`,
  `can_resume` только при `current_space == source_space`, `source_space_current` в ответе),
  `cancel_model_swap` (`:1677-1682`, `failed` CAS→`cancelled`), `resume_model_swap` (`:1717-1749`,
  `blocked` при несовпадении MSI, `_ensure_job` только при совпадении), `maybe_schedule_rebuilds`
  (`:2701-2723`, сравнение по `source_space`).
- **Моё независимое доказательство (не тест Builder):**
  - P1: смена **размерности** конфига во время сборки (настоящая смена пространства) → job `failed`,
    `reason_code=source_space_changed`, ACTIVE = старая модель, конфиг `None`, live-векторы старого
    пространства целы, state `failed`, `can_cancel=True`, `can_resume=False`. Гвард на реальную смену
    пространства жив.
  - P2: смена **base_url** во время сборки + индуцированный сбой embed → сборка автоматически продолжена,
    `maybe_schedule_rebuilds` → `activated`, конфиг переключён на новую модель, live-векторы нового
    пространства. Прежний дефект (ложный `source_identity_changed` и нерабочий resume) не воспроизводится.
- **Проверка на parent 4aec98f13:** тест `f1_provider_change…` падает `assert 'failed' == 'activated'`
  (ровно исходный дефект), `f1_failed_resume…` — `source_identity_changed != source_space_changed`,
  `f1_failed_is_cancellable` — `can_cancel False`.

### MS-R1-F2 — **RESOLVED**
- **Что читал лично:** `web/api/memory_agi.py` — `_probe_target_dimension` (`:597-644`, реальный
  `llm_probe.probe_openai(kind="embeddings")` по существующему credential pool, наружу только
  alias/status/dims/latency), preview (`:704-767`, `new_dims` больше не подставляется от старой модели,
  добавлены `dimension_known`/`same_model`), probe endpoint (`:770-783`, `_require_global_admin`),
  start (`:844-870`, авто-проба при отсутствии `dim`, 422 `dimension_required` при неудаче);
  `graphrag_rebuild.start_model_swap` (`:1436-1444`, отказ без размерности при смене модели);
  UI `web/app.js:30347-30381` (probe при смене модели без явной размерности, `new_dims` только фактическая),
  `:30430-30441` (`setEmbedSwapManualDims`, `embedSwapConfirmDisabled`), `web/index.html:5717-5745`
  (раздельные строки, «размерность не определена», ручной ввод, кнопка disabled).
- **Моё независимое доказательство:**
  - P7 (реальная проводка, не мок `_probe_target_dimension`): `start` без `dim` → ровно **один** вызов
    `probe_openai(kind="embeddings", model=text-embedding-3-large)` → `new_dims=4`, зарегистрирован target
    `dims=4`, маркер `model_swap:180938d0db59f94…` (канонический MSI), секрета в ответе нет.
  - P8: проба невозможна (пустой credential pool) → HTTP **422** `dimension_required`, новых строк
    поколений нет (`rows=1`).
  - P6: ручная неверная размерность (4 при фактических 8) → сборка падает, старый ACTIVE и live-векторы
    целы, конфиг не переключён.
  - UI (Browser Use, реальный Chrome): проба успешна → «Размерность проверена пробой выбранной модели: 4 ·
    12 мс», confirm активен; проба неуспешна → «размерность не определена», поле ввода, confirm **disabled**,
    после ввода `6` — enabled, «размерность 6».
- **Проверка на parent:** `f2_start_without_dimension…` (`ok is True`), два API-теста — `AttributeError`
  (эндпоинта/функции нет). RED воспроизведён.

### MS-R1-F3 / MS-R1-F4 — **RESOLVED**
- F3: в рендере нет `(8 изм.)` (`legend_ok=true` в моём Browser Use прогоне), строки «Раньше:/Теперь: …
  · размерность N» раздельные, при равной размерности — отдельная строка «Размерность не меняется (N)»
  (`index.html:5720-5732`); при неизвестной размерности — «размерность не определена».
- F4: в видимой строке ошибки — человеческий текст (`embedSwapErrorLabel`, `app.js:30444-30466`), сырой
  `reason_code` только внутри `<details data-embed-swap-diagnostics>` (`index.html:5786-5794`); тест
  ассертит отсутствие `knn_dim_mismatch` в видимой строке и наличие в диагностике — прошёл.

## 2. Вердикт по строкам (дельта + сохранённые инварианты)

| Row | Вердикт | Доказательство r2 | Что проверено лично |
|---|---|---|---|
| MODEL-SWAP-01 | **PASS** | `test_model_swap_01_provider_only_no_generation`, `..._canonical_model_name_is_same_space`; start при том же каноническом MSI → `required=False`, поколений 1→1; UI provider-only — warning отсутствует, `preview==0`, `config_posts>=1` (Playwright) | `start_model_swap`: `same_space` по MSI до регистрации; `source_space` не влияет на provider-only путь. Регрессии нет. |
| MODEL-SWAP-02 | **PASS** | `..._02_warning_names_old_and_new`, `..._02_dimension_only_requires_rebuild`; preview отдаёт `old/new/old_dims`, `new_dims=null` при неизвестной; UI 1440/390 показывает обе модели и фактическую размерность | Preview не подставляет старую размерность; до confirm `config_posts==0`, поколений не создаётся. Осталась неточность копирайта N1 (не блокер). |
| MODEL-SWAP-03 | **PASS** | `..._03_04_05_full_flow`, `..._03_resume_after_restart_from_checkpoint`, `..._03_cancel_keeps_old_index`, `..._03_crash_after_ready_finalized_by_tick`, `..._03_executor_uses_target_model_override`, F1-тесты; мои P1/P2/P3/P6 | Cancel из `failed` реально CAS→`cancelled` и оставляет старый ACTIVE; resume при совпавшем MSI действительно доводит сборку (P2); при несовпавшем — `blocked`, кнопка Resume скрыта. Ограничение B1 (видимость ошибок при авто-повторе) — backlog, не блокер. |
| MODEL-SWAP-04 | **PASS** | full-flow: пока сборка идёт, конфиг пуст, ACTIVE старый, `_index_generation_ok=True`, live-векторы `[0.5]*8`; P2 до активации — конфиг `None` | `_validate`/`_activate` не трогают live до готовности; смена provider во время сборки не меняет effective-конфиг (P2: `config=null` до активации). |
| MODEL-SWAP-05 | **PASS** | `..._05_source_change_during_build_never_activates` (модель), мой P1 (размерность); all-targets finalize (`_finalize_model_swap`) + `..._05_dimension_change_switches_ddl`; счётчики `graph_facts` неизменны | Валидный MSI-guard: и модель, и размерность вне подтверждённого flow дают `source_space_changed`, активации нет. Канонический маркер не ломает обычный compat-путь (полный набор r1 + 268 focused). |

## 3. Прогоны (фактические команды/результаты)

Окружение: `C:\Users\main\AppData\Local\Python\bin\python.exe`, `PYTHONPATH=<worktree>`, `-p no:cacheprovider`.

| Команда | Результат |
|---|---|
| `pytest tests/test_embed_model_swap_ux.py -q` | **19 passed**, 24.3 s |
| `pytest <10 focused файлов> -q` (`test_graphrag_identity_reindex`, `test_embed_simplify_2026_11_24`, `test_embed_identity_compat_restart_legacy`, `test_p0_embed_admission_msi`, `test_p0_embed_503_failover`, `test_embed_identity_compat`, `test_asap6_embedding_generations`, `test_summary_memory`, `test_embedding_control_plane_asap4`, `test_webapp_memory_overview_api`) | **268 passed**, 50.7 s (первая попытка зависла на окружении после ~117 тестов, процесс снят; каждый файл отдельно: 14+10+9+10+19+27+15+79+69+16 = 268 passed; повторный общий прогон — 268 passed) |
| RED: `git checkout 4aec98f13 -- <4 product файла>`, `pytest tests/test_embed_model_swap_ux.py -k "f1_ or f2_"` | **6 failed / 0 passed** — причины выше; затем `git checkout HEAD --`, `git status --porcelain` пуст, хеши файлов восстановлены (см. §5) |
| `node --check web/app.js` (по evidence Builder) | не перепроверял отдельно: UI-тест исполняет `app.js` в Chromium и падает при синтаксической ошибке |
| `git diff 4aec98f13 21da28821 \| grep -E "^\+.*(CREATE TABLE\|ALTER TABLE\|CREATE INDEX)"` | **0** |

## 4. Независимые probe (временные скрипты вне репозитория, реальные `DatabaseService`+sqlite-vec, детерминированные embed)

| # | Вход | Результат |
|---|---|---|
| P1 | старт swap `gemini-embedding-001(8) → text-embedding-3-large(8)`, во время сборки `models.embedding_dim=4`, `run_job` | job `failed` / `source_space_changed`; ACTIVE `gemini-embedding-001`; конфиг `None`; live `[0.5]*8` целы; state `failed`, `can_cancel=True`, `can_resume=False` → **гвард реальной смены пространства работает** |
| P2 | во время сборки `base_url → https://new-provider.test/v1`, embed сначала падает, затем успешен; `resume`/tick/`run_job` | после сбоя job автоматически `queued` (`retry_on_schedule`); сборка дошла до `activated`, ACTIVE и конфиг = `text-embedding-3-large`, live-векторы нового пространства → **provider drift больше не ломает смену модели** |
| P3 | детерминированный сбой swap, затем `resume_tick_once` (include_failed=False) | job `queued` (`retry_on_schedule`), строка `building`, tick вернул `["graph_facts_vec"]` → авто-повтор (см. MS-R2-B1) |
| P4 | `start(model=NEW, dims=4)`, провайдер возвращает 8 | start ok, target `dims=4`, job → `queued`/`retry_on_schedule`, ACTIVE старый, конфиг не изменён, live старого пространства цел |
| P5 | `_probe_target_dimension("…")` при пустом credential pool | `{"ok": false, "error": "no_embedding_credential"}`, полей с секретами нет |
| P6 | как P4, но post-release schedule заглушен, чтобы поймать исходную причину | job `failed`, `reason_code=OperationalError`, state `failed`, `can_cancel=True`, `can_resume=True`, старый индекс/конфиг целы |
| P7 | `POST /memory/embedding-change/start` без `dim`, реальная `_probe_target_dimension` (stub `probe_openai`) | один вызов `kind=embeddings`, модель = новая; `new_dims=4`; строка поколения `dims=4`, маркер `model_swap:<msi>`; `secret_in_response=false` |
| P8 | тот же start, но credential pool пуст | HTTP 422 `dimension_required`, `probe={"ok": false, …}`, поколений 1 (новых нет) |
| P9 | тот же сценарий «doomed rebuild» на parent `4aec98f13` (`start(model=NEW)` без размерности) | `OperationalError: Dimension mismatch … Expected 8 … received 4`, job → `queued`/`retry_on_schedule` → **поведение авто-повтора существует и на parent (не регрессия корректива)** |

## 5. Мутации (все откатаны; `git status --porcelain` пуст, хеши совпадают)

| # | Мутация | Результат | Кем убита |
|---|---|---|---|
| M1 | `model_swap_state`: `can_cancel` без `failed` | **KILLED**, 2 failed | `..._f1_failed_resume_after_transient_space_drift`, `..._f1_failed_is_cancellable` |
| M2 | `start_model_swap`: отключён guard «смена модели без размерности» | **KILLED**, 3 failed | `..._f2_start_without_dimension_is_blocked`, `..._f2_api_probes_actual_dimension`, `..._f2_api_probe_failure_blocks_confirmation` |
| M3 | `_configured_space_identity`: вернуть provider-inclusive составляющую (эмуляция дефекта r1) | **KILLED**, 2 failed | `..._f1_provider_change_during_build_keeps_rebuild`, `..._03_04_05_full_flow` |
| M4 | `app.js`: `newDims` по умолчанию снова `oldDims` (без probe) | **KILLED**, 1 failed | `test_model_swap_ui_warning_progress_1440_390` (Playwright: ожидался `{"model": NEW, "dim": 4}`) |

Восстановление: копии файлов, побайтовое совпадение `git hash-object` (`graphrag_rebuild.py`
`63f63a94b`, `memory_agi.py` `f8e17e877`, `app.js` `a7087ea03`, `index.html` `2092802ab`,
тест `e0a0458c6`), HEAD `f2a4b6426`.

## 6. Write scope / DDL / флаги / секреты

- Изменённые файлы: `services/graphrag_rebuild.py`, `web/api/memory_agi.py`, `web/app.js`,
  `web/index.html`, `tests/test_embed_model_swap_ux.py` (+ docs evidence) — все в `MODEL-SWAP.write_scope`.
- **ΔDDL = 0**, **новых флагов = 0**, **новых таблиц/хранилищ = 0**, новых эндпоинтов сверх
  preview/state/start/cancel/resume — только `POST /memory/embedding-change/probe` (в разрешённом наборе),
  с `_require_global_admin`.
- Секреты: наружу только alias/status/dims/latency (P5/P7); идентификатор `model_swap:` содержит MSI
  (model+dimension+preprocessing), не provider/URL/ключ.

## 7. UI — оба обязательных слоя

- **Playwright (в файле, реальные утверждения):** 1440×900 и 390×844, реальные `web/index.html`+`app.js`,
  route-стаб API: warning называет обе модели и фактическую `4`; `probe` вызван один раз;
  `config_posts == 0` до confirm; `start_body == {"model": NEW, "dim": 4}`; прогресс «123 из 500»,
  `state=building`; видимая ошибка без `knn_dim_mismatch`, код — в диагностике; `scrollWidth <= innerWidth+1`;
  `console errors == []`; provider-only — без warning и без preview; fallback — поле ввода, confirm disabled
  до валидного числа, затем `dim: 6`.
- **Browser Use (независимый визуальный слой):** реальный Chrome 157.0.8103.79 (изолированный профиль,
  локальный `web/` + тот же стаб `/api`), 1440×900 и 390×844. Probe-success: панель «Требуется перестройка
  векторного индекса», «Раньше: gemini-embedding-001 · размерность 8 / Теперь: text-embedding-3-large ·
  размерность 4», причина, «Размерность проверена пробой выбранной модели: 4 · 12 мс», кнопки доступны,
  горизонтального overflow нет (1475/1490 desktop, 390/390 mobile, кнопка 191×34 внутри 390).
  Probe-failure: «размерность не определена», подсказка, поле ввода, confirm disabled; после ввода `6` —
  enabled, «размерность 6»; overflow нет. Иерархия/читаемость/перенос длинных имён моделей — в порядке.
- **Ограничение слоя:** API замокан (стаб), поэтому UI-слой не доказывает серверные маршруты; серверная
  часть доказана probe P7/P8 и тестами на реальном `DatabaseService`. Progress-панель визуально
  проверялась Playwright (stub pending), не Browser Use.

## 8. Findings

### Blocking — нет

### MS-R2-N1 — non-blocking, Low (копирайт)
**Строка «Размерность проверена пробой выбранной модели: N» показывается и тогда, когда пользователь ввёл
размерность вручную (проба не выполнялась).**
- Где: `web/index.html:5734-5741` и `:6539-6546` (`v-else` при `dimension_known`), `web/app.js:30376-30380`
  (`preview.dimension_known = !!preview.new_dims` — истинно и для явного числа из поля).
- Repro: изменить только `models.embedding_dim` (8 → 4), сохранить; панель утверждает, что размерность
  «проверена пробой», `probe === null`.
- Expected: различать «определена пробой» и «указана вручную»; Actual: одна формулировка на оба случая.
- Не блокер: смысл (размерность подтверждена пользователем) сохранён, функция работает.
- **Что изменить:** условие показа — `w.probe && w.probe.ok` для «проверена пробой», иначе
  «Размерность указана вручную: N».

### MS-R2-N2 — non-blocking, Low (точность evidence)
**Builder evidence утверждает, что неверная ручная размерность падает с `dim_changed`; фактически
`reason_code=OperationalError`.**
- Факт: P6 — `sqlite3.OperationalError: Dimension mismatch … Expected 8 … received 4`;
  `reason_code` = имя класса исключения, поэтому `embedSwapErrorLabel` отдаёт общий текст
  «Перестройка остановлена из-за ошибки», а `OperationalError` виден только в диагностике.
- Требование F4 (без сырых кодов на экране) не нарушено; страдает объяснимость и точность evidence.
- **Что изменить:** в evidence r2/финальном отчёте заменить `dim_changed` на фактический код; отдельной
  задачей — маппить dimension-mismatch в человеческий «Провайдер вернул вектор другой размерности».

### Backlog
- **MS-R2-B1 (BACKLOG_ONLY, унаследовано, не регрессия корректива):** детерминированный сбой swap
  немедленно переоткрывается: `run_job` → post-release `maybe_schedule_rebuilds(include_failed=False)`
  (`graphrag_rebuild.py:2181`) → swap-ветка (`:2701-2723`) вызывает `_ensure_job` без учёта `include_failed`
  → CAS `failed→queued` (`retry_on_schedule`) → `fire_and_forget(run_job)`. Следствие: состояние `failed`
  и список ошибок почти не видны (панель показывает «Ожидает запуска»), повтор идёт без backoff до Cancel.
  Доказано на кандидате (P3/P4) и на parent `4aec98f13` (P9). Предложение: уважать `include_failed` в
  swap-ветке либо bounded retry-счётчик; отдельная задача.
- **MS-R2-B2 (BACKLOG_ONLY):** `_probe_target_dimension` при `ok=true` без `dims` пишет в `attempts`
  статус `"ok"` — косметика диагностики.
- **MS-R1-B1…B4** (из r1) остаются открытыми как backlog без изменений: прямой `POST /api/config` во время
  swap (теперь отменяемо, но state-aware 409 — отдельная задача), `_apply_swap_config` без read-after-write,
  отсутствие двухцелевого теста all-targets, узкая гонка cancel/activate.

## 9. Классификация residuals Builder

| # | Residual | Классификация | Комментарий |
|---|---|---|---|
| 1 | Реальная смена модели/rebuild не выполнялась | **accepted-RFL** | Runtime-механика проверена на реальном state machine/БД; первая реальная смена — postdeploy live proof агентами (не owner). |
| 2 | Прямой `POST /api/config` обходит UI | **accepted + BACKLOG B1(r1)** | Смешивания нет, `failed` отменяем; state-aware guard — отдельная задача. |
| 3 | Другая размерность требует пробной/явной размерности | **closed** | Проба + ручной ввод + 422 + отказ start без размерности; доказано P7/P8 и тестами. |
| 4 | `old_model_available` по конфигу, не live-probe | **accepted-RFL / BACKLOG** | Текст панели совещательный. |
| 5 | Нужен `EMBED_CONTROL_PLANE_ENABLED=ON` | **accepted** | Дефолт ON; при OFF старый индекс жив. |
| 6 | Нет DDL/флага/нового хранилища | **подтверждено** | Дифф: 0 `CREATE/ALTER`, 0 новых флагов. |

## 10. Условие выпуска

1. Блокеров нет: слайс можно готовить к штатному релизу (обычные гейты; отдельного разрешения owner не
   требуется — PET_PROJECT, флаг включения не добавлялся).
2. Строки 03/04/05 остаются `delivered_awaiting_evidence` до первой **реальной** смены модели: warning →
   confirm → progress/restart/cancel → old index serving → атомарное переключение; 01/02 — preprod live.
   Эти проверки выполняют агенты; owner на QA не назначается.
3. Non-blocking N1/N2 исправить в ближайшем наборе правок (копирайт/точность), не задерживая релиз.