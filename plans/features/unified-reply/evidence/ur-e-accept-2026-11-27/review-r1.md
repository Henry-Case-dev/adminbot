# UR-E-ACCEPT R1 — независимое ревью инкремента UNIFIED-REPLY

- **Роль:** Reviewer (read-only по продукту/тестам/картам)
- **Кандидат:** `aeac505b4e3b0e2fd8316c6826398740cc6e4643`
- **База:** `9516c912554bb1062f62a63b6689f418c1cb5425` (deployed 2.58.257)
- **Ветка:** `feat/ur-e-accept-2026-11-27`
- **Worktree:** `WorkspaceData/worktrees/…/ur-e-accept-1ef96b25076e-1e7769b0`
- **Дата:** 2026-11-27
- **Проверено:** delta `9516c9125..aeac505b4` (2 коммита: тест-онли `87215cb4a`,
  продукт `aeac505b4` — `services/direct_execution.py` +29/−14, тесты +172/−…,
  фикстура, evidence).
- **Вердикт:** **APPROVED_FOR_RELEASE_PREPARATION** (0 blocking; 5 nonblocking).
  VERIFIED не заявляется: продукт не деплоился, postdeploy-проверка нового
  предела ещё не выполнялась.

## 1. Три опоры (что проверено лично)

### 1.1 Код и вызывающие

`services/direct_execution.py::run_adaptive_chain` (строки 1269–1280):

- `explicit_steps = (orchestrator_max_steps() or None) if budget.limits_on else None`
  — прежний контракт сохранён: env-политика действует только при budgets ON;
- `safety_steps = orchestrator_budget_for_window(limits.window_tokens).max_steps`
  — ЧИСТАЯ деривация окна (пол `ORCHESTRATOR_MAX_STEPS=4`, потолок
  `ORCHESTRATOR_STEPS_HARD_MAX=16`), env не протекает:
  `resolve_orchestrator_budget` действительно применяет
  `_apply_ceiling(limits.max_steps, orchestrator_max_steps())` (строка 344),
  поэтому использовать `limits.max_steps` было нельзя — при budgets OFF это
  протащило бы env в safety-предел. Выбор Builder корректен;
- `max_steps = explicit_steps or safety_steps` — всегда int ≥ 1 (не `None`);
- останов — существующая ветка 1299–1302: `stop_reason="max_steps"`,
  `limitations.append`, `degraded=True`; `evidence_sources`/`tool_context`
  не обрезаются (см. 1.3);
- `meta["max_steps"] = int(max_steps)` (1431) — фактический предел; порядок
  присваивания после `meta.update(limits.as_meta())`, ключ перекрывает
  деривационное значение; продуктовых потребителей `chain_meta["max_steps"]`
  нет (grep services/web: только логи/наблюдаемость);
- fuse/дедлайны (`orchestrator_max_time_seconds`, `ChainBudget.deadline`,
  `limit_skip`) не изменены; новых флагов, таблиц, эндпоинтов, промптов и
  квот инструкций нет (diff — только этот файл + тесты/фикстура/evidence);
- единственный путь adaptive — `run_tool_phase` (вызовы 2655 и 2678), один
  исполнитель Direct/Initiative; предел применяется в обоих режимах
  (search-first second chain и обычный adaptive).

### 1.2 Тесты и ассерты

Прочитаны новые/переписанные тесты; проверено, что они различают дефект:

- `tests/test_unified_reply_ur_b_search_first.py::TestAdaptivePhysicalStepBound`
  (8 тестов): бесконечный fake-LLM (новый query каждый раунд) + router с новым
  непустым материалом. Ассерты: `llm.calls == chain_meta["max_steps"]`,
  `4 ≤ calls ≤ 16`, `reason == "max_steps"`, `len(router.dispatched)==calls`,
  `len(evidence_sources)==calls`, все с контентом, `degraded is True` — это
  дискриминирует (на базе 201 вызов, см. `rev_probe_ban02.txt`). Тест
  `test_hard_cycle_cap...` инъектирует окно 262144 → 16; проверяет отсутствие
  17-го вызова. Тесты env=25/env=3 реально проверяют авторитет политики.
- `tests/test_bgs05_budgets.py` — два теста переписаны, не удалены:
  `test_window_derived_steps_are_a_safety_limit` (128k → ровно 8, 9-е решение
  не исполняется, `max_steps=8`, `limits_enforced=True`, `max_total_calls=0`)
  и `test_chain_without_window_uses_legacy_floor_as_limit` (окно 0 → 4,
  `reason=max_steps`, `window_source=fallback_default`). Прежнее покрытие
  «env-потолок связывает» сохранено (`test_chain_env_ceiling_binds`, 2 шага);
  `test_env_step_ceiling_ignored_when_off` (`tests/test_smart_exec_ab_round1114.py`)
  по-прежнему доказывает, что при OFF env=1 не применяется (3 шага).
- `tests/test_ur_c_sched.py` — schema-pin: вместо `== latest == 48`:
  `_SCHEMA_VERSION_SLOT_CLAIMS == 42` (независимый якорь на v42),
  `<= latest`, `PRAGMA user_version == max(migration_steps().version)` и
  фактическое наличие `slot_claims`; повторный `initialize()` — no-op.
  Ослаблением не является: удалён только замороженный номер (ломался на v49),
  дискриминирующая часть усилена независимым источником.
- `tests/js/ur_ban08_ui_test.js` — грузит реальный `web/app.js`, вызывает
  боевые `f3ApplyModuleRegistry`/`workspaceTabLabel`/`workspaceGroupTab`/
  `_workspaceGroupsFor`/`_normalizeConfigItems`/`canEditConfig`.
  `tests/test_webapp_js_unit.py::test_js_unit_ur_ban08_direct_workspace`
  запускает его через `_run_js` (ненулевой exit/отсутствие маркера = fail).
- `tests/test_ur_17_historical_dialog.py` — см. находку REV-UR-E-R1-02:
  проверяет фикстуру, а не продукт.

### 1.3 Независимый контрпример (мой, не прогон Builder)

Скрипт `review-r1-raw/rev_probe_ban02.py`: fake-LLM просит новый материал
каждый раунд, router отдаёт новый непустой результат, окно инъецируется
(131072), budgets форсируются через `resolve_chain_limits_for`. Фактические
результаты (`review-r1-raw/rev_probe_ban02.txt`):

| Сценарий | База 9516c9125 | Кандидат aeac505b4 |
|---|---|---|
| budgets ON, env не задан | **121 вызов** (остановлен только предохранителем пробы) | **8**, `max_steps`, degraded, 8 источников |
| budgets ON, env=25 | 25, `max_steps` | **25**, `max_steps` (политика авторитетна) |
| budgets ON, env=3 | 3, `max_steps` | **3**, `max_steps` |
| budgets OFF, env=3 | 121 (env не применяется) | **8**, `max_steps`, `limits_enforced=false` |
| budgets OFF, env=25 | 121 | **8**, `limits_enforced=false` (env не протёк) |
| budgets OFF, окно недоступно | 121 | **4**, `fallback_default`, `limits_enforced=false` |

Материал не теряется: `evidence`/`ctx_facts` = числу вызовов во всех
вариантах; `degraded=true`; `stop_reason=max_steps` честный.

### 1.4 UI (UR-BAN-08), независимый рендер

Playwright, реальный `web/app.py` (локальный backend, синтетическая подпись),
`review-r1-raw/rev_ui_probe.json` + скриншоты:

| Viewport | Порядок первых 3 | Всего | settings: групп | Верхний статус | H-overflow | pageerrors |
|---|---|---|---|---|---|---|
| 1440×900 | overview→inspector→settings | 8 | 2 (3 параметра) | «Исполняется», «Источник: заводское значение», «Проверено: …» | нет (1440=1440) | 0 |
| 390×844 | то же | 8 | 2 (3 параметра) | то же | нет (390=390) | 0 |

Подписи: «Как бот отвечает», «Что бот видел», «Дополнительные настройки».
На overview `[data-cfg-key]` = 0 (нет сетки параметров); legacy `GOODMORNING_TZ`/
`SUMMARY_TIMEZONE` не видны; таб-полоса при 390 — `overflow-x:auto`
(scrollWidth 936 / clientWidth 340), но те же уровни доступны сеткой кнопок
ниже (достижимость сохранена), высота табов 44 px. Никаких изменений в
`web/*` кандидат не вносит, поэтому Browser Use как отдельный человеческий
рендер не обязателен; независимый реальный рендер сделан Playwright'ом и
скриншоты просмотрены лично. Ограничение: локальный backend без PG даёт
403/503 по чужим виджетам (7 ответов) — артефакт стенда, не «Прямых ответов»;
полный каталог 11 групп проверяется JS-тестом.

### 1.5 Прод (read-only, метаданные)

Один и тот же SSH-ключ, только чтение (`review-r1-raw/rev_prod_checks.txt`):
HEAD = `9516c912554b…` (deployed), APP_VERSION 2.58.257, `/tmp/ur-e9-*`
COUNT=0, диск 54% (44G свободно). Структура фикстуры UR-17 сверена с
прод-БД по метаданным (без текстов): 23 сообщения, 5 отправителей,
media {text 16, video 3, photo 4}, reply-рёбра 8 внутри окна + 5 на
сообщения до окна, 1 `initiative_reply` — полностью совпадает с фикстурой и
тестом. Тексты не выгружались и не сравнивались (приватность).

## 2. Findings

| id | class | severity | суть | evidence | disposition |
|---|---|---|---|---|---|
| REV-UR-E-R1-01 | IN_SCOPE (evidence hygiene) | minor | `index.md` §5 утверждает «удалённой trap'ом» и «LEFTOVER=0», но `raw/prod-e9-live-run.txt` содержит только `TMPD_LEFT=/tmp/ur-e9-8sW1Vi`; проверки остатка в артефакте нет | raw/prod-e9-live-run.txt:9; мой прод-чек: COUNT=0 | Не блокирует продукт. Builder/Orchestrator: добавить фактическую проверку очистки в артефакт либо честно записать, что каталог оставался и удалён позже. |
| REV-UR-E-R1-02 | IN_SCOPE (test scope) | minor | `tests/test_ur_17_historical_dialog.py` не исполняет продуктовый код (нет импорта `services.*`): он проверяет согласованность фикстуры с самой собой; «разрешение reply-рёбер» тест делает сам, а не продукт | тест, строки 23–33, 90–121; мутация `addressed_to` → 2 failed | Не блокирует инкремент; **строки UR-17/17.3/ACC-D6 нельзя закрыть как product-verified** этим прогоном. Структурная достоверность фикстуры подтверждена мной по прод-метаданным; модельная часть остаётся live/preprod. |
| REV-UR-E-R1-03 | BACKLOG_ONLY (test quality) | minor | JS-тест раскладки групп подставляет свой список `GROUPS` (11 групп), поэтому дрейф реального каталога он не поймает; проверяется маршрутизация `workspaceGroupTab`, а не инвентарь каталога | tests/js/ur_ban08_ui_test.js:103–149 | Порядок/подписи/read-only защищены мутациями (2/2 падают); инвентарь групп — в бэклог, не блокер. |
| REV-UR-E-R1-04 | BACKLOG_ONLY (product behavior note) | minor | Предел = deривация окна: 4 при окне ≤65k/недоступном резолвере, 8 при 128k, 16 при ≥262k. Для малых окон это ровно прежнее отменённое «4 шага», т.е. глубина исследования на таких моделях вернулась к 4 (ранее — без предела) | rev_probe_ban02.txt (base 121 → candidate 8/4) | Соответствует решению Orchestrator по UR-BAN-02 (физический анти-цикл, не квота объёма). Наблюдать `reason=max_steps` в проде; при жалобах на глубину — пересмотр пола/формулы, не отключение. |
| REV-UR-E-R1-05 | BACKLOG_ONLY (docs) | trivial | Шапка модуля `direct_execution.py:93–101` всё ещё говорит «незаданная политика = ограничения нет» без исключения для шагов (docstring'и обновлены); в `index.md` база `test_webapp_js_unit.py` указана «7 failed / 42 passed», фактически на 9516c9125 — 7 failed / 41 passed (кандидат 7/42; набор падений идентичен) | diff; rev_pytest_base.txt / rev_pytest_candidate.txt | Косметика; поправить при следующем касании файла. |

Процедурное (не finding, без влияния на вердикт): Builder применил
`git worktree remove --force` к своему одноразовому red-check дереву. Дерево
было своё, остатков нет (`git worktree list` не содержит его), продукт не
затронут; правило «never --force» всё же нарушено — на будущее: сначала
проверка чистоты/достижимости, затем обычный `remove`.

## 3. Строки

| Строка | Что подтверждено этим ревью | Что осталось |
|---|---|---|
| UR-BAN-02 | adaptive-chain больше не безграничен: база 121+ → кандидат 8/16, `reason=max_steps`, материал сохранён, degraded; env-политика авторитетна при ON и не протекает при OFF; fuse/дедлайны не тронуты; новых флагов/таблиц/квот нет | Строка остаётся **PARTIAL**: общий LLM-tool-loop (`services/tool_loop.py:2171`) по-прежнему ограничен прогрессом/`_NO_PROGRESS_ROUNDS` (это owner-решение §6.4, не дефект инкремента), retry-генерации отдельно не перепроверены; после деплоя нужна agent-owned проверка эффективного предела в проде (лог `adaptive chain budget | max_steps`, `adaptive chain done | reason=max_steps`). |
| UR-BAN-08 | Структура витрины: 3 смысловых уровня в порядке overview→inspector→settings, боевые подписи, 8 вкладок, на overview нет сетки параметров, legacy-ключи read-only и не видны, inspector только у mod_direct; JS-тест реальный, мутации порядка и подписи падают; независимый рендер 1440/390 без overflow и pageerrors | Продуктовых остатков нет; карте нужна привязка evidence (сейчас строка PENDING без evidence). Полный каталог групп проверен тестом с собственным списком (REV-03). |
| UR-30.5 | Код и тесты per-chat слотов подтверждены на 9516c9125 (62 passed): два чата в разных поясах в одном свипе, слот в поясе чата (17:00Z = 18:00 Berlin), DST Berlin spring без дубля, рестарт/повторный тик без повтора, атомарный claim, `missed_slot_expired` ровно один раз, `next_due_utc` в зоне чата | Строка в карте устарела («blocked: не реализовано»): PM/Orchestrator должны обновить reason/привязку evidence; живое наблюдение расписания в проде этим ревью не выполнялось (и не требуется как блокер). |
| UR-ACC-E5 | Саммари по локальным слотам 00/06/12/18 в двух поясах, DST/смена зоны без повторной отправки, ручное Summary в зоне чата — тесты подтверждают (`test_manual_summary_prompt_uses_chat_zone_not_global`, `test_two_chats_fire_at_own_local_time_same_sweep` и др.) | Только привязка карты; live-наблюдение не заявляется. |
| UR-ACC-E6 | Goodmorning наступает по часу GOODMORNING_TIME в поясе каждого чата; отдельной действующей настройки пояса рассылки нет; `GOODMORNING_TZ` — legacy-fallback и скрыт | Оговорка Builder'а принимается: per-chat значение ЧАСА отсутствует (один каталожный час, применяемый локально). Если PM прочитает «собственному локальному GOODMORNING_TIME» как per-chat значение часа — строка не закрывается этим evidence. Решение о трактовке — PM/Orchestrator. |
| UR-17 | Хронологическая серия и reply-рёбра фикстуры достоверны: независимо сверено с прод-БД (23/5/13 = 8+5/1), мутация адресации падает | Product-verified нет: тест не исполняет продукт (REV-02). Модельно-зависимое воспроизведение — live/preprod. |
| UR-17.3 | Детерминируемая часть (speaker/target, чужой ответ не уходит другому) уже доказана UR-D `TestDeliveryBoundary`; фикстура дополнительно фиксирует 13 рёбер | Живая атрибуция после коррекции — live/preprod; строку нельзя закрывать только фикстурой. |
| UR-17.6 | Тест честно фиксирует необъявляемость рефрена при одном ходе бота (`refrain_observable=false`, причина названа); фикстура не содержит сценарных маркеров | Наблюдение `DIRECT_FINAL_REPEATED_TEXT` и межходовый рефрен — live; enforcing-ветка снята ранее (superseded), строка остаётся PENDING. |
| UR-ACC-D6 | «Диалог пройден целиком» в объёме реально существующего окна 07:45–08:15: полнота, хронология, треды, адресация — подтверждены (данные сверены с прод-БД) | Отсутствие навязчивого рефрена «4 утра/диагноз» и проверка фактов — модельная/live часть; строку нельзя закрыть детерминированным replay. |
| UR-ACC-E9 | Прогон на проде: 7 passed на deployed SHA 9516c912…, боевой интерпретатор, временная SQLite; негативные тесты (`silent` без L2-вызова, `failed_send != success`, `refused_reaction != delivery_success`) прочитаны и проходят локально на том же коде (7 passed) | Postdeploy-проверка ИМЕННО этого кандидата (новый предел в проде) ещё не выполнена; артефакт очистки требует правки (REV-01). |

## 4. Что остаётся live / preprod (не подделывать)

1. UR-17.2/17.4 («Рофлослав», «диагноз придумывал другой человек») — сценариев
   в персистентной истории нет; синтетический replay их не заменяет. Живое
   наблюдение, не блокер по BOUNDED ACCEPTANCE.
2. UR-17.6 — межходовый рефрен требует ≥2 ходов бота в живом диалоге.
3. UR-ACC-D6 — отсутствие навязчивого рефрена и фактическая проверка — live.
4. UR-ACC-E9 — postdeploy на новом кандидате: эффективный предел шагов и
   `reason=max_steps` в проде (agent-owned), после деплоя.
5. UR-30.5/E5/E6 — только привязка карты; отдельного live-наблюдения не
   заявляю.

## 5. Ограничения доказательств

- Новый код не деплоился; все выводы — кандидат + локальные прогоны.
- Полный 36-файловый набор Builder'а я не повторял; прогнал затронутые
  наборы (см. `rev_pytest_candidate.txt`) и воспроизвёл все 9 «предсуществующих»
  падений и на базе (`rev_pytest_base.txt`), и на кандидате — наборы node id
  идентичны, новых падений нет.
- UI-проверка — локальный backend без PostgreSQL (подмножество каталога;
  403/503 по чужим виджетам), не прод; продуктовый UI кандидат не меняет.
- Browser Use не использовался: изменение не затрагивает визуальный вывод;
  независимый реальный рендер выполнен Playwright + просмотр скриншотов.
- E9-прогон на проде с заглушками LLM/router (честно указано Builder'ом);
  реальных сообщений/расходов не было.
- Тексты фикстуры UR-17: провенанс структуры сверен с прод-БД; «синтетика»
  текстов заявлена Builder'ом и мной не перепроверялась (не выгружал
  приватные тексты).
- HTTP healthz прода с рабочей машины недоступен (сетевой путь); факт
  деплоя подтверждён SSH-проверкой HEAD/версии и записью E9-артефакта.

## 6. Артефакты

`review-r1-raw/`: probe-скрипт и вывод (кандидат/база), pytest-наборы,
мутационные контроли, JSON+скриншоты UI, прод-проверка. Хеши —
`review-r1-raw/SHA256SUMS` и sha256 этого файла (см. отчёт Orchestrator).