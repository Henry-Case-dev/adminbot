# MOD-ACL-UX-01 M4B B3 — implementation (кандидат, 2.58.226 → ветка)

- Дата: **2026-11-21**. Ветка `feat/mod-acl-m4b3` от production-базы
  `1cc019ad55bd26f465353ba97588cfc28ead859b` (**2.58.226**).
- Кандидат (HEAD ветки): **`237bf6103d03cb603ca6e02b634c374431ef8654`**
  (`c1 35f4fd882` → `c2 153825aa4` → `c3 39cb1f5e3` → `933ffc4e2` nested-scroll guard → `237bf6103` B3-R1-01 fix).
- Роль артефакта: отчёт Builder по 15 B3-строкам scope
  `evidence/m4b/b3-scope-2026-11-21.md`. Версия **не поднималась**, релиз не
  собирался, deploy не выполнялся, prod/SSH/БД/LLM не трогались.

## 1. Состав изменения (12 файлов, DDL 0)

| Файл | Δ | Что |
|---|---|---|
| `web/app.js` | +664/−9 | 5 ключевых стадий (`EXP_KEY_STAGES`/`keyStages`/`fullRoute`), индикаторы памяти (`memoryIndicators`/`memoryLinks`), честный «последний успех» QRNG (`randomLastSuccess`), живая лента (`experienceRows`/`experienceLessonRows`/`experienceFeedRows`/counts/empty-reason), загрузка уроков (`loadExperienceLessons`, reset по scope), аддитивные ветки `statusSourceMeta`/`_statusRecordFrom` (`experience`/`lesson`), `statusUnknownView` (**S15-11**), `_expEmptyStateOf` (**S15-05**) |
| `web/index.html` | +262/−14 | 5 плиток памяти + раскладка/техсчётчики в `<details>` + ссылки; «последний успех» и ссылка в «Случайность»; «Цепочка опыта (5 ключевых стадий)» + «Развернуть цепочку»; полная 8-стадийная цепочка в аналитике «Опыта»; лента «Опыт/Уроки» с фильтром и `v-sfeed`; честные `unknown`/503 |
| `web/static/app.css` | +82/−1 | `.mem-ind*`, `.mem-link(s)`, `.sfeed-viewport--experience` (144 px), `.exp-feed*`, `.exp-chain*` |
| `web/api/memory_overview.py` | +56/−1 | **D6**: аддитивные `facts_confirmed`/`facts_last_created_at`/`facts_last_24h`/`facts_last_7d` в существующем `GET /api/memory/expired-overview`; fail-open `null`; только COUNT/MAX по `graph_facts` |
| `tests/js/m4b3_experience_feed_test.js` | +598 | новый контракт B3 (стадии/лента/статусы/пустота/503/QRNG/память/инвентарь/порядок) |
| `tests/js/mod_acl_ux_m4b_feeds_test.js` | +133 | **MAC-S15-04**: устойчивость лент (длинные имена, `ts=null`, wheel/touch, hover/focus, новые элементы, modal, reduced-motion) |
| `tests/js/asap8_v63_w3_status_logs_test.js` | +103/−14 | осознанно: компактная память (5 индикаторов, `<details>`, ссылки) + точная ветка U04.1 (инварианты сохранены) |
| `tests/js/evol001_005_widgets_test.js` | +21/−5 | осознанно: 5 лент «Мониторинга» + 1 лента «Опыта» на **одном** контроллере SFeed |
| `tests/test_evol020_ui.py` | +33 | осознанно: 5 ключевых стадий на «Статусе», 8 — в аналитике; API по-прежнему 8 |
| `tests/test_mca16_experience_block_e_round1039.py` | +67 | новый `test_s15_07_foreign_lesson_never_active_in_status_or_api` |
| `tests/test_webapp_memory_overview_api.py` | +101 | D6: shape/0/null/fail-open + read-only bind-параметры |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | +908 | новый финальный e2e (served-байты, 4 viewport, привязка к sha256 + snapshot) |

Запреты соблюдены: `services/`, `config/`, `handlers/` — 0 изменений; новых
флагов/гейтов/маршрутов/лент/API нет; ACL-резолверы, M1/M2/M2.1/M3 и
`web/api/memory_agi.py` не тронуты; `APP_VERSION` = `2.58.226` (не менялся);
DDL 0 (`git diff -U0 1cc019ad5..HEAD` не содержит `CREATE/ALTER/DROP TABLE`).

## 2. Что закрыто (15/15 строк B3)

| Строка | Итог | Доказательство |
|---|---|---|
| MAC-S6-308 | закрыта | 5 смысловых плиток вместо вертикальной ведомости; раскладка «Просрочено» и техсчётчики — в `<details>`; ссылки `#/memory/rag`, `#/oversight?tab=runs`; node §10/§7, e2e `*_five_indicators`, `*_tech_in_details`, `*_no_right_number_ledger` (4 viewport + 131 проверка, включая «нет трёх вложенных скроллов» и 4 состояния дорожки «Уроки») |
| MAC-S6-MEM-01 | закрыта (D6) | `facts_confirmed`/`facts_last_created_at`/`facts_last_24h`/`facts_last_7d` аддитивно, fail-open `null`, DDL 0; 5 индикаторов «Активные факты (+24ч/7д) / Требуют перепроверки / Просрочены / Убеждения / Последнее обновление»; `null → «—» + причина`, измеренный `0` остаётся `0` (pytest `TestFactsMetricsD6` 4/4; e2e `*_facts_numbers`, `empty_unknown_not_zero`) |
| MAC-S6-REST-01 | закрыта | «последний успех» = `last_batch.created_at` («последний квантовый батч»); только откат → «последний откат» без слова «успех»; нет батча → «—»; ссылка `#/modules/random`; `data-random-details`/`data-random-uses` (MCA-10a/10b) сохранены и открываются (e2e `random_draws_panel_kept`, `random_uses_panel_kept`, `fallback_label_honest`, `none_last_success_dash`) |
| MAC-S7-FEED-04 | закрыта | «Статус»: 5 ключевых стадий (порядок сервера) + «Развернуть цепочку» → `#/modules/experience`; API по-прежнему 8 стадий; полная 8-стадийная цепочка — в аналитике «Опыта» (та же проекция, один вызов API) |
| MAC-S7-FEED-01 | закрыта | одна лента в существующей карточке «Опыт» под показателями; фильтр Всё/Опыт/Уроки; окно 144 px (диапазон 112–160), `overflow-x: hidden`; 1440/1920/390/360 без h-скролла (e2e `*_feed_window`, `*_no_h_overflow`) |
| MAC-S7-FEED-02 | закрыта | опыт: время/тип/стадия/статус/исход; урок: правило/статус/время/scope/основания/применения; «действует» только при серверном `applied===true`; `unverified` → «не проверен», `llm_hypothesis` не активен (node §4 + мутация, e2e `track_lesson_applied_only`) |
| MAC-S7-FEED-03 | закрыта | тот же `SFeed` (`v-sfeed`, ядро `step` не менялось), pause/resume после ручного скролла, деталь — существующее окно `#record`, дедуп по ключу, никаких POST/PUT при отрисовке; e2e `feed_autoplay_runs`/`feed_wheel_pauses`/`feed_resumes`/`detail_*` |
| MAC-AC-18 | закрыта | реальные события: `status.experience.items` (только `kind='applied'`) + `/api/memory/lessons`; опыт ≠ урок (разные дорожки), честные нули/причина нуля по серверным counters/semantic_lag/job |
| MAC-S6-311 | закрыта | инвентарь: `data-experience`=1, `data-random-source`=1, `data-expired-block`=1, `#status-logs`=1, stories-блок на «Статусе»=1, лента=1, полная цепочка=1 (node §11; e2e `*_single_blocks`) |
| MAC-S6-310 | закрыта | порядок сон → последний LLM-вызов → бюджеты; высоты карточек различаются (динамическая высота last call), инлайновых фиксов нет (node §12; e2e `*_order_sleep_exec_budgets`, `*_dynamic_heights`) |
| MAC-S15-04 | закрыта | полный resilience-набор: длинные имена, `ts=null`, wheel/touch-drag, hover, потеря фокуса, новые элементы, modal-пауза, reduced-motion — позиция не сбрасывается в начало (node §8: 8 сценариев; e2e `feed_*`, `reduced_motion_no_motion`) |
| MAC-S15-05 | закрыта | (a) 1000/0 при rejected/duplicates → «недостаточно доказательств…»; (b) `pending>0` + job null/failed → «semantic backlog N, worker …»; (c) `null ≠ []`; выключено — отдельная причина (node §7; e2e `empty_evidence_reason`, `worker_backlog_reason`, `worker_not_evidence_reason`) |
| MAC-S15-07 | закрыта | клиентский фильтр по `scope_chat_id`/`scope==='global'` + negative fixture (сервер вернул чужой урок — не активен); Python scoping обоих источников (`test_s15_07_...`), e2e `*_lesson_hidden_foreign`, `scope_no_foreign_lesson` |
| MAC-S15-11 | закрыта | 503 → «неизвестно» + «последний успешный ответ экрана: …», данные не обнуляются; вечный спиннер убран; «Записей опыта пока нет» при ошибке не показывается (node §8; e2e `fail_unknown_state`, `fail_last_success_time`, `fail_not_zero_experience`) |
| MAC-S6-SCN-01 | **READY_FOR_LIVE** | Playwright на served-байтах 1920/1440/390/360: 131/131 проверок, скриншоты привязаны к sha256 served-байт + snapshot-хешу + scope global→chat. Production-derived snapshot **не снимался** (SSH/prod запрещены границей задачи) — фикстура синтетическая, limitation записан в отчёте; натуральное TMA-наблюдение остаётся за Reviewer/Release-волной |

Паркуется по D2 (не реализовывалось): **MAC-S6-345**, **MAC-AC-15** —
acceptance требует страницу полной трассы (новый контракт вне M4B); поля
латентности/ошибки уже выкачены B2 (D1) и не переизобретались.

RFL (не B3, пассивное ожидание, не занимают слот): **MAC-S6-307**,
**MAC-S15-03**, **MAC-S6-FEED-03**, **MAC-S6-346**.

## 3. Точные проверки (фактические прогоны на кандидате)

Все прогоны — worktree кандидата, cwd = корень worktree, Python —
`C:\Code\Python\adminbot\.venv\Scripts\python.exe`.

1. **Node (12/12 OK)**: `mod_acl_ux_m4b_feeds_test.js`,
   `m4b3_experience_feed_test.js`, `m4b_lastcall_test.js`,
   `m4b_observer_test.js`, `asap8_v63_w3_status_logs_test.js`,
   `round1025_f11_status_grid_test.js`,
   `round1025_f6_analytics_memory_test.js`, `round1024_dossier_feed_test.js`,
   `asap_ui02_status_ribbons_test.js`, `soul1_w5_initiative_panel_test.js`,
   `round1020_ui_test.js`, `evol001_005_widgets_test.js`.
2. **Pytest, затронутые наборы (65 passed)**:
   `test_webapp_memory_overview_api.py test_evol020_ui.py
   test_asap8_v63_b03_memory.py test_mca16_experience_block_e_round1039.py
   test_webapp_oversight_api.py test_oversight.py`.
3. **Широкий web/память sweep (135 файлов, `-q`)**: `3033 passed,
   40 failed`. Те же 40 падений **воспроизведены на базе `1cc019ad5`**
   (`Compare-Object` — пустое расхождение списков): pre-existing
   (nav-snapshot/названия модулей/version-readme/jargon), не связаны с B3.
4. **B1 e2e (served bytes, 6 viewport)**: `138/0` — `M4B-STATUS-E2E-OK`
   (отчёт и скриншоты писались в temp; принятые артефакты B1 не менялись).
5. **B2 e2e**: `92/0` — `M4B-B2-STATUS-E2E-OK` (temp).
6. **B3 e2e (новый)**: `131/131`, `M4B-B3-STATUS-E2E-OK`;
   `plans/.../b3/e2e-report.json` (served sha256 `app.js 9e4cfd6f…`,
   `index.html d7f293dd…`, `app.css b6675a10…`; snapshot `9573eeb7…`).
7. `node --check web/app.js` → OK; `py_compile` изменённых модулей/тестов/
   e2e → OK.
8. Проверка эффективной конфигурации: фикстуры e2e покрывают
   `experience.enabled=false` (карточка честно «выключено»), 503 на
   `/api/status` и `/api/memory/*`, `facts_* = null`, отсутствие
   `last_batch`/`last_fallback_at`. Заводские значения не менялись:
   новых флагов нет, `APP_VERSION` не менялся.

## 4. Что осталось непроверенным (честно)

- Живая TMA-сессия и натуральные события (реальный 503, натуральный
  image-only вызов, натуральный чужой урок) — не фабриковались; строки
  S6-307/S15-03/S6-FEED-03/S6-346 остаются RFL с уже действующим wait.
- Production-derived snapshot `/api/status` + `/api/memory/*` не снимался
  (граница задачи: без SSH/prod). E2E поддерживает его через
  `MOD_ACL_M4B3_SNAPSHOT`; при появлении файла отчёт автоматически
  переключит `snapshot_source` и хеш.
- Визуальная оценка владельцем не требовалась: скриншоты 4 viewport + 8
  состояний приложены, все проверки — Playwright.

## 5. Откат

Изменение чисто UI + один аддитивный read-only ответ API; откат — возврат
деплоя на `1cc019ad5` (2.58.226). Данные/схема не меняются (DDL 0), поэтому
откат не требует миграций и не теряет пользовательских настроек.

## 6. B3-R1-01 (focused fix r1)

Блокер `review-r1.md` (`d5b5cfa78`) исправлен коммитом **`237bf6103`**:
«Уроков пока нет» — только после успешного пустого ответа; 503/недоступность —
«Состояние уроков неизвестно» + `experienceLessonsAt` (время последнего
успешного ответа ленты или «ещё не было»); busy — «Уроки загружаются…»;
idle — «Уроки ещё не загружались»; «Всё» при недоступных уроках —
«Состояние ленты неизвестно». Детали RED/GREEN, DOM-тексты и тесты —
`b3-r1-01.md`. NB-1 закрыт доступностью полного timestamp (title/aria);
NB-2/NB-3/NB-4 остаются backlog ревью.
