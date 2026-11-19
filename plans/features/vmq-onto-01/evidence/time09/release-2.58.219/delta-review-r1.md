# 2.58.219 delta review R1 — VMQ-TIME-09 (per-run years/exclusions)

**Reviewer:** независимый Reviewer (сессия внедрения), read-only по product/tests.
**Verdict:** **Approved for deploy of exact tip 0fce97a14**. Не VERIFIED: реального production-хода, SQL↔UI сверки и effective production state в этой сессии нет.
**Дата ревью:** 19.11.2026 (локально, UTC+3).

## 0. Точный кандидат и границы

| Параметр | Значение |
|---|---|
| Ветка | release/vmq-time09-2.58.219 |
| Tip | 0fce97a14338521a24d94f560e896ebcb19f9492, tree 16d950648547e158fc11fbd9a975fa7ce1fa0d65 |
| Content tip | f80cba08ff6c444395753e77885ea2e37e2f308f, tree 9ee5f650f88b5690bef771cb7ded8c1e15c84da8 (merge + bump) |
| Merge | 7db82f57dbc7ee56813d382ee720a83d244ffc46, parents e6239230 + f4d67b33 |
| База / rollback | e6239230656dd807ba1ba63a9913a86c09ccefef (2.58.218, content 50b1dd6b, schema 48, DDL 0) |
| Одобренный product source | f4d67b332705b54892b86faca52f5a7545c12bf2 (fix/vmq-time09) |
| Product review r2 | plans/features/vmq-onto-01/evidence/time09/review-r2.md @ master 337667763129c974cca2d09e63de75b32c4081d5, APPROVED FOR RELEASE PREPARATION |
| Release worktree | .../vmq-time09-release-2-58-219-32fa164aef74-386e6702, clean (git status --porcelain = 0) |

Проверено git log/diff/cat-file по точным SHA, не по рабочему дереву.
git diff --name-status e6239230..0fce97a14 = 59 файлов: 7 product, 6 release-evidence (доки), остальное — TIME-09 tests/evidence и 30 version-pin файлов. Коммиты: 7db82f57d (merge --no-ff), f80cba08 (bump 2.58.219), fe774630f/0fce97a14 (docs-only; git diff f80cba08..0fce97a14 = только 6 файлов под plans/features/vmq-onto-01/evidence/time09/release-2.58.219/).

**Product/test equality:** 6 product-файлов и 6 TIME-09-тестов побайтово равны f4d67b33 (git rev-parse <sha>:<path> совпал). tests/test_round1025_f8_registry.py отличается только APP_VERSION pin 2.58.217 → 2.58.219 (плюс route hash из product-ветки). Посторонних product-файлов нет: изменены только services/mca_retrieval_context.py, services/direct_chat_service.py, web/api/routes.py, web/app.js, web/index.html, новый web/static/status-analytics.js, config/settings.py (APP_VERSION).

**Сохранность соседних линий:** services/mca_random_source.py и tests/test_qrng_f01_activation_batch_scope.py не имеют diff к e6239230 (blob F-01 4192f033.../17d754ab...); voice/Vision/composer/DB/миграции не менялись (diff product = 7 файлов). services/database.py, services/pg_db.py, deploy_v2.9.2.py, web/static/app.css, web/app.py, handlers/web.py, web/api/memory_overview.py, services/memory_diagnostics.py байт-идентичны базе. Схема остаётся **v48**, DDL 0, миграций нет. APP_VERSION = "2.58.219"; @api_router: 76 декораторов / 63 уникальных пути, sha256 маршрутов 4faa0a5379a9943d7b0f11403a051777eb779a033c3bc069a1b3300cb7392ee7 (осознанный L-F11S-1 re-pin, новых endpoints нет).

Manifest dry-run на фактическом tip: deployed_sha=0fce97a14, version=2.58.219, dirty_tracked=false, previous_sha=null (в чистом дереве нет .deploy/release.json); артефакт manifest-dry-run.json фиксирует previous_sha=e6239230 через явно описанную реконструкцию prior-манифеста, которая удалена. Rollback на e6239230 согласован: schema 48, DDL 0, данных не меняем.

## 1. Что именно проверено в реализации

- **Per-turn данные, не aggregate.** RetrievalRequest.trace_id аддитивен; при None kwarg не добавляется (_trace_kwargs), событие байт-паритетно. Реальный путь: _handle_turn(correlation_id) → _build_user_content(..., correlation_id) → _build_rag_block(..., trace_id) → _rag_unified_rows/_rag_facts/_rag_retrieve → RetrievalRequest(trace_id=...); _build_old_episodes и period-selection emission получают тот же trace. direct_turn_selection пишется turn_trace.note_selection(snapshot.trace_id, ...), т.е. тем же correlation_id.
- **API-проекция.** GET /api/direct/turn-diagnostics (существующий read-only endpoint) получил selection.blocks[].years/years_present, selection.memory_period, bounded retrieval[] и stages.retrieval. Второй mca_events_query(trace_id=selected_id, chat_id=chat_id, limit=32) — один bounded read, окно 400 строк не расширяется; period_selection отфильтрован; cap 6 первых по ts; строки проверяются по chat_id.
- **Ноль ≠ неизвестно.** Producer всегда пишет years/excluded dict (возможно пустой), поэтому новые события дают present=true; отсутствие usage_json — present=false. API сохраняет различие через isinstance(..., dict); UI: yearsText({}) = «нет фактов», yearsText(null) = «нет данных»; excluded_present=false = «нет данных», present=true и все нули = «исключений не было».
- **R17/безопасность.** В retrieval[] только ts/outcome/reason_code/policy/period/years/present/excluded/presence; свободный текст (fact_text, note) не проходит; years/excluded — коды/целые в закрытой схеме. RBAC endpoint остался can_access_chat; UI рендерит секции только global admin, non-admin не делает запрос.
- **UI/store.** Один loader/store на Статус и Аналитику; seq отбрасывает stale-ответы, проверяется chat-scope, TTL-кэш без поллера; aggregate /api/memory/retrieval-coverage не вызывается (в app.js строки нет). При смене хода memoryYearCoverage=null, busy=true, aria-busy=true, старые строки не показываются; «последний ход» только при turn=1, выбранный ход — «ход N из M». app.css не менялся, новые стили inline 44 px.
- **Тесты — не тавтологии.** Node: реальные проверки yearsPresent, measured zero/unknown, excludedPresent, primaryRun/latestRun, render-маркеры, запрет %/canvas. Pytest: реальный emit_stage_event с trace_id, паритет без него, period_selection не создаёт строку, cap 6 первых по ts, measured empty vs missing, R17-маркер, 403, truncated. Playwright: реальный рендер index.html+app.js+app.css на 1280/390/320 со стабами реальных payload-схем.

## 2. Независимо выполненные проверки

| Проверка | Команда / результат |
|---|---|
| Node TIME-09 | node tests/js/vmq_time09_year_coverage_ui_test.js → **VMQ-TIME09-UNIT-OK** |
| Pytest TIME-09 | pytest tests/test_vmq_time09_turn_coverage.py -q → **13 passed**, 0 failed (6.25 s) |
| Affected 16 | 16 файлов из evidence → **482 passed**, 0 failed (38.29 s) |
| Mandatory 24 | 24 файла (общий набор) → **386 passed**, 0 failed (23.58 s) |
| Playwright | tests/ui_vmq_status_analytics_e2e.py → ok=true, **66/66**, console 0, retrieval_coverage=0, overflow 0 на 1280/390/320 |
| JS full | 123 файла (без module_fixture.js): **119 pass / 4 fail**; те же 4 (asap6_wave2_ux_tabs, evol_cog_scene, round1025_ia_routing, ur_ui_settings) падают и на базе e6239230 (проверено в чистом worktree qrng-f01) → новых регрессий нет. Включая module_fixture.js, каталог 124 vs 123 — это счётчик файлов, не провал |
| Мутация 1 | Удалён yearsPresent из _runView (node в temp-копии) → AssertionError: F1: view model обязан нести yearsPresent; откат → OK |
| Мутация 2 | _runView.yearsText возвращён к yearsText(run.years или null) → AssertionError: F3: измеренный ноль — «нет фактов», не «нет данных»; откат → OK |
| Product diff check | git diff --check e6239230..0fce97a14 -- web services tests config → 0; node --check для app.js/status-analytics.js → 0 |
| Manifest | python tools/release_manifest.py --dry-run на tip → version 2.58.219, deployed_sha 0fce97a14, dirty false; артефакт с previous_sha e6239230 воспроизводим только с описанной реконструкцией (см. findings) |
| Browser Use | Реальный Chromium через browser-use на том же harness со стабами: Status + Analytics, 1280/390/320, scrollWidth==innerWidth, кнопки 44×44, console 0, без clipping; stale-probe: в полёте [data-rc-run]=0, aria-busy=true, spinner=true; после ответа «ход 2 из 2» и 1 строка; клик «Подробнее в Аналитике» открывает карточку (hash теряет ?tab=memory, state остаётся memory) |

**Мутационная копия** — отдельный temp-каталог только с 4 файлами; product/worktree не изменялся и остался чистым. Browser Use harness — временный сервер на 127.0.0.1:8842 (тот же tests/ui_vmq_status_analytics_e2e.py + M.TMA_STUB), после проверки остановлен; production/SSH не использовались.

### 2.1. Состояния и риск-челленджи

- Status: чипы годов Writer-фактов, пять причин исключений, «ещё вызовов: 1», ссылка в Аналитику; на 1280/390/320 порядок после «Здоровья памяти» и до «Инициативы» сохранён.
- Analytics: карточка между «Цикл памяти» и «Embeddings», два вызова, периодный details, «Периодный добор — объяснение ограничений», footer «один ход, не среднее…».
- Unknown vs zero: Playwright status_zero_writer_no_facts, status_excluded_unknown, analytics_excluded_unknown; Node F1/F3; в моём Browser Use measured zero и «нет данных» различаются.
- Stale/previous: mid-flight строки скрыты, метка «ход 2 из 2»; возврат в Статус сбрасывает turn=1 (Playwright status_resets_to_latest/status_last_request_turn1).
- retrieval=[] (старый ход) — Writer-часть остаётся, текст «Событий retrieval с привязкой к этому ходу нет»; 0 обращений к aggregate.

## 3. Findings

### Blocking product defects: нет

Ни одного IN_SCOPE блокирующего дефекта не найдено: состав поезда точен, product равен одобренному f4d67b33, обязательные наборы/мутации/визуальный контракт проходят, F-01/QRNG и voice не затронуты.

### Nonblocking findings

| # | Severity | Тип | Evidence (repro/expected/actual) | Disposition |
|---|---|---|---|---|
| P1 | medium (procedural, исправить до live-check) | Runbook §3 SQL/подписи | Repro: SELECT ... WHERE event = 'mca07_retrieval' → SQLite OperationalError: no such column: event; фактическая колонка — event_name (services/database.py:243-249, mca_events.query_events). Также §3 ищет «Покрытие годов»/«Покрытие годов по ходам», а фактические заголовки — «Покрытие памяти по годам»; §3.4 упоминает «хост» в retrieval[], которого в схеме нет. Expected: исполняемая read-only проверка. Actual: шаги 1–2 падают, шаг 3 не находит заголовок. | **Не блокирует deploy preparation.** Исправить runbook до postdeploy live-check; next_check ниже уже содержит корректное event_name и фактические заголовки. Это документационный дефект, не product. |
| P2 | low (product, backlog) | Ошибка вторичного retrieval-запроса | direct_turn_diagnostics ловит исключение второго mca_events_query и ставит retrieval_rows=[]; stages.retrieval=false, UI пишет «Событий retrieval с привязкой к этому ходу нет» — это выглядит как измеренный ноль, а не «не удалось прочитать». Repro: статический путь web/api/routes.py:2743-2755 + web/static/status-analytics.js:341-345; runtime не наблюдался, БД-сбой не имитировал. Expected: явное degraded/unknown. Actual: честное «нет событий» при сбое. | BACKLOG_ONLY: добавить флаг ошибки вторичного чтения при следующем касании; не блокирует. |
| P3 | low (UX, backlog) | Годы после третьего чипа | CHIPS_MAX=3; _writerRow.chipsTotal вычисляется, но нигде не выводится; _runView.chips тоже slice(0,3). При 4–8 годах в блоке/вызове годы 4+ не видны и нет «ещё N лет». Repro: Node sortedYears возвращает 8, шаблоны рендерят 3; acceptance «сколько фактов каждого года» при многолетнем блоке неполон. | BACKLOG_ONLY (унаследованный дизайн, не блокер): показать «ещё N» или все 8 лет. |
| P4 | nit (UX, backlog) | Hash после «Подробнее в Аналитике» | Клик ведёт в memory-вкладку (state верный), но normalizeRoute срезает query и hash становится #/oversight; reload открывает дефолтную вкладку. Repro: Browser Use click → location.hash == '#/oversight'; тот же паттерн у существующего openStoriesAnalytics. | BACKLOG_ONLY/nit; не влияет на текущий экран. |

### Evidence nits (не блокируют)

- **N1** (low, evidence): red-corrective-time09.json — 65/11, финальный e2e — 66/12; продукт не затронут. Подтверждено чтением артефакта.
- **N2** (nit, evidence): git diff --check e6239230..0fce97a14 ругается не только на red-base-time09.txt:39, но и на CRLF во всех строках red-base-time09.json, red-corrective-time09.json/.txt, time09-playwright.json (5 evidence-файлов). Product/tests/config чисты (git diff --check по ним = 0). Артефакт не переписывался.
- **N3** (nit, a11y): refresh ⟳ того же хода оставляет memoryYearCoverageLoading=false (aria-busy=false, без spinner); при смене хода busy корректен. Принято ранее; не блокер.
- **N4** (evidence): manifest-dry-run.json снят на content tip f80cba08, а не на финальном 0fce97a14; deployed_at 18.11.2026 16:46Z при дате релиза 19.11. previous_sha=e6239230 воспроизводим только с реконструкцией prior-манифеста (описана и удалена). Runbook §0.3 требует пересобрать manifest на фактическом production checkout; для dry-run это не блокер.
- **N5** (claim): limitations.md/runbook §2 заявляют Browser Use blocked (WinError 10061). В этой ревью-сессии Browser Use был доступен и выполнен на candidate UI со стабами (1280/390/320). Это уточнение среды, не product-дефект; production/real backend всё равно не проверялись.

## 4. Live obligation: postdeploy-only, nonblocking wait approved

Живая обязанность VMQ-TIME-09 — **только postdeploy**: per-run годы/исключения строятся из production durable-событий direct_turn_selection + mca07_retrieval, связанных одним trace_id; новый код впервые начинает писать mca07_retrieval.trace_id после выката 2.58.219. Preprod/синтетический ход не является доказательством production-пути, поэтому PM может установить live_when=postdeploy. **Ожидание не блокирует deploy preparation** (сборку, проверки, деплой и откат); оно лишь парковит финальную live-сверку до первого реального хода и не позволяет объявлять VERIFIED раньше.

Runbook §3 в текущем виде содержит дефект SQL (event вместо event_name); перед выполнением проверки его нужно исправить. Ниже — корректный, self-contained next_check для ledger binding.

### approved_postrelease_wait

```json
{
  "nonblocking": true,
  "reason": "The per-run years/exclusions view is a projection of production durable events (direct_turn_selection and mca07_retrieval linked by one trace_id); the deployed 2.58.219 code is the first producer of mca07_retrieval.trace_id, so the real per-run reconciliation cannot be observed before a real production direct-chat turn after the deploy.",
  "trigger": "The first real direct-chat turn after the 2.58.219 deploy that emits mca07_retrieval with a non-null trace_id and a direct_turn_selection/retrieval payload for the same trace_id.",
  "next_check": "Agent-owned read-only check (runbook §3, corrected before execution; actual column is event_name, not event): SELECT ts, trace_id, chat_id, outcome, reason_code, usage_json FROM mca_events WHERE event_name='mca07_retrieval' AND trace_id IS NOT NULL ORDER BY ts DESC LIMIT 5; take the newest trace_id, read all same-trace mca_events rows, compare usage_json.years/excluded/period_fill with Status and Analytics headings 'Покрытие памяти по годам' and the retrieval rows, confirm stages.retrieval=true and retrieval[] is R17-only; record live_turn: checked with trace_id/chat_id/time/result, or live_turn: no_real_turn without inventing data.",
  "owner": "DevOps/Reviewer agent (owner is not QA)",
  "contract_ref": "plans/features/vmq-onto-01/evidence/time09/release-2.58.219/postdeploy-runbook-2.58.219.md @ 0fce97a14"
}
```

## 5. Ограничения и честные пробелы

- Нет production/SSH/деплоя/реального хода; VERIFIED не заявляю. Effective production gates, реальная БД и фактическая выдача retrieval не проверялись.
- Playwright/Browser Use используют стабы реальных payload-схем; это доказывает UI-контракт и рендер, но не реальный backend/production-путь. Реальный SQL↔UI parity остаётся postdeploy (§4).
- Визуальный осмотр Browser Use — на точных candidate-байтах UI, но со стабами; production-конфигурация/данные не воспроизводились.
- Product/tests/maps не редактировались; этот артефакт — единственная запись (в main checkout, без commit). Временные probe-файлы/сервер удалены; скриншоты Browser Use остаются во временном каталоге и не являются repository evidence.
