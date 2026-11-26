# SMART-EXECUTION-RELIABILITY-01 — следующий инкремент (PM-план, 2026-11-27)

- **Роль:** PM, planning-only. Продукт, тесты, настройки, `progress_scope.json`, карты и
  `workflow_state.md` не редактировались; production/SSH/LLM не вызывались.
- **Канонический planning root:** `C:\Code\Python\adminbot` (ветка `master`, HEAD `8d7c9adb2` — docs-only).
- **Фактический прод:** **2.58.254**, `10f389d74`, ветка `release/mod-acl-egress-2.58.254`,
  identity `verified_deployed`, NRestarts 0, schema v48 / DDL 0, Settings 477 без изменений,
  backup keep=2 (deploy evidence `mod-acl-ux-01/evidence/release-2.58.254/deploy-2.58.254.md`).
- **Очередь:** `smart-execution-reliability-01`, position 3, P0, `execution_state=acceptance_in_progress`.
  MOD-ACL закрыт, кроме `MAC-S4-171` (нужен реальный клиент) — эта строка запаркована и слот не держит.

## 0. Итог

1. **Инженерных PENDING-строк в эпике нет.** Остаток — только postdeploy-acceptance:
   **8 unique REVIEW-строк / 80 записей**. Новых эпиков, кода, DDL, флагов не требуется.
2. **Рекомендованный инкремент — `S12-WAVE-258254`:** приёмочная волна на фактическом проде
   `10f389d74` существующими harness'ами (v1.4.0 → v1.5.0) + одно read-only измерение Experience.
   Это **evidence-only** инкремент: ни бампа версии, ни деплоя, ни правок продукта.
3. **Прежняя приёмка 2.58.236 не переносится по коду:** деплой-линия с тех пор materially
   изменилась (см. §2). Перепривязка старых артефактов была бы нечестной.
4. **Ни одна из 8 строк не закрывается только привязкой** уже существующих артефактов; 4 строки
   имеют частичное доказательство, которое уменьшает объём волны (§6).

## 1. Реальное состояние (проверено по картам и Git)

| Карта | required записей | VERIFIED | REVIEW | PENDING | unique REVIEW-строки |
|---|---|---|---|---|---|
| `requirements-map.json` (SMART core) | 828 | 794 | 34 | 0 | `SXR-L1-01`, `SXR-L4-01`, `SXR-L8-01` |
| `requirements-map-fc-amendment.json` (FC v2) | 705 | 660 | 45 | 0 | `SFC-5-10`, `SFC-12-07`, `SFC-13-03`, `SFC-14-03` |
| `requirements-map-exp-amendment.json` (E-TRUNC/E-LAG) | 4 | 3 | 1 | 0 | `EXP-E-DOD-B-01` |

Уточнения, важные для планирования:

- `SFC-5-10` живёт в `additional_requirements` FC-карты (2 записи), не в `items` — поэтому
  подсчёт «по items» его теряет; гейт `S14-FC-RESOURCES` его видит и краснеет именно на нём.
- `EXP-E-LAG-01` **VERIFIED** на 2.58.246 (`deploy-2.58.246.md`, sha `b63d586e…`): тик
  `status=due reason=retry_due` от измеренного лага, курсор 95160→95260, backlog 2605→1165,
  без busy-loop. Остаётся только `EXP-E-DOD-B-01`.
- `SXR-L2-01`, `SXR-L6-01`, `SXR-L7-01`, `SXR-A1-04`, `SFC-12-09` — VERIFIED, в работу не входят.
- Гейты сейчас (воспроизведено read-only):
  `plan` main 509/manual 359/errors 0; `plan` exp 15/manual 2/errors 0;
  `review S12-ACCEPT` errors **34**; `review S14-FC-RESOURCES` errors **13**; `review S17-FC-ACCEPT` errors **32** —
  ровно класс «postdeploy-only must use READY_FOR_LIVE or VERIFIED» на REVIEW-строках.
- **Строк «PENDING, но готовых» нет.** Все помеченные PENDING записи — `context`/`duplicate`, не обязательства.

### 1.1 Точный блокер по каждой строке

| Строка | Срез / live | Что уже наблюдено | Точный недостающий факт (precondition) |
|---|---|---|---|
| `SXR-L1-01` | S12 / postdeploy | effective config: master budgets OFF, скрытого enforcement нет, capacity-резолвер доступен (2.58.236) | tool-loop **на реальной модели**: >4 раундов, >6 вызовов, ≥3 вызова в одном раунде, usage/статистика сохранены; budgets ON + override. Сейчас только scripted-LLM (`plumbing`) |
| `SXR-L4-01` | S12 / postdeploy | локальное чтение `services/tool_loop.py`, 132 124 симв., `source=local`, `verified_running`, commit==deployed, `network_calls=0` | использование результата **в ответе**; сценарий checkout ≠ deployed SHA (не выдан за работающий код) |
| `SXR-L8-01` | S12 / postdeploy | I1, I2 (spool, курсор, fresh rows) | I3 (допустимый урок принят / запрещённый отклонён), I4 (reason codes), I5 (инциденты), I6 (изоляция retrieval по chat scope) — read-only факты |
| `SFC-5-10` | S14 / postdeploy | OFF не ограничивает, ON 120/600/24/64/100000/20/32, сохранённые настройки уважаются | реальная production-конфигурация: сохранённый старый бюджет при effective OFF **не** продолжает enforcement на штатном пути |
| `SFC-12-07` | S17 / postdeploy | A–J как plumbing; production — только A | production-наблюдение B–J (в первую очередь B: сложная проверка при OFF идёт за прежние пределы; D/E: сохранённая настройка и OFF) |
| `SFC-13-03` | S14 / postdeploy | различимость 7 состояний как plumbing | production-метрики: отказ провайдера, бюджет при ON, скрытое enforcement; `deadline_exceeded` не универсален; частичный результат не «авария» |
| `SFC-14-03` | S17 / postdeploy | clean smoke на 2.58.236 (11 вызовов, `supported/current`, 1414 симв., 3 evidence, 0 записей) | сквозной результат на **новых независимых формулировках** + отсутствие деградации обычного фактчека; одно synthetic-subject мало |
| `EXP-E-DOD-B-01` | S9 / preprod | reasoning-only/length восстановление детерминировано; 2 прохода 2.58.236, throughput 60→327 | измерение после 2.58.246 (≥24 ч фактически прошло): успешность батчей, throughput, доступность новых событий при отстающем архиве, durable-курсор через реальные рестарты. Локально артефактов после 24.11 **нет** |

Внешние условия (проверены по evidence, не по догадке): LLM-провайдер в проде **вызывается**
(2.58.248: `LLM HTTP 400`/`truncated_reasoning`, но не 402), при этом `402 insufficient_balance`
исторически наблюдался и остаётся риском для генеративных под-проверок; embedding-контур
(apinet/Google) отдельный и на эти строки не влияет.

## 2. Почему нужен новый прогон, а не перепривязка

Деплой-линия (`release/mod-acl-egress-2.58.254`) — не `master`; master отстаёт и содержит
старый `services/tool_loop.py` (933 строки против 2338 в проде). `git merge-base`:
`0e4a144d` — предок `10f389d74`, но **не** предок `HEAD`. Любые «уже исправлено» проверки на
master недействительны для приёмки (это уже записано в plan §8.5).

Дрейф от момента сбора S12-evidence (`e0cc93246` → `10f389d74`):

| Файл | Δ |
|---|---|
| `services/tool_loop.py` | 352 строки изменено |
| `services/direct_chat_service.py` | +2944 |
| `services/mca_retrieval_context.py` | +674 |
| `services/summary_memory.py` | 232 |
| `services/auto_budget.py` | 105 |
| `services/tool_router.py` / `tool_schemas.py` | 84 / 20 |
| FC-продукт (`factcheck_*`, `search_*`) | без изменений, кроме `search_service.py` 29/10 |

Вывод: свойства L1/L4/L8 и FC-бюджетов нужно подтвердить **на текущих байтах**, а не переносить.
FC-часть при этом устойчива: её продукт почти не менялся, риск регрессии там низкий.

API harness'а на 2.58.254 на месте (проверено в дереве релиза): `budget_gate.resolve_budgets`/
`budgets_enabled`, `tool_loop.ChainLimits.as_meta`/`resolve_chain_limits`, `model_capacity.
CapacityResult.as_window_meta`/`resolve_capacity`, `direct_execution.build_evidence_pack`/
`run_simple_tools`, `DirectChatService._l2_write_answer`, `ToolLoopResult.finalize_mode`.
Значит v1.4.0 запускается как есть; расширения — аддитивные (§4), не новый механизм.

## 3. Рекомендованный инкремент `S12-WAVE-258254`

**Пользовательский итог (одно предложение):** бот на текущем проде больше не обрывает длинную
цепочку проверок на середине, отдаёт честный частичный ответ и не возвращает старые скрытые
лимиты факт-чека, когда бюджеты выключены.

**Это не реализация, а приёмка:** продукт уже задеплоен; инкремент собирает недостающие
production-факты и закрывает строки привязкой, либо честно оставляет их с точным блокером.

### 3.1 Состав (две полосы, один review)

| Полоса | Строки | Чем |
|---|---|---|
| E1 — SMART + Experience | `SXR-L1-01`, `SXR-L4-01`, `SXR-L8-01`, `EXP-E-DOD-B-01` | `smart_live_canary.py` v1.5.0 + read-only измерение Experience |
| E2 — FC | `SFC-5-10`, `SFC-12-07`, `SFC-13-03`, `SFC-14-03` | `fc_live_canary.py` v1.5.0 (bounded provider-бюджет) |

Полосы независимы (разные harness'ы, разные строки) и могут идти параллельно; review — один,
по двум артефактам. Частичное закрытие разрешено: E1 не ждёт E2 и наоборот.

### 3.2 Bounded write scope (только evidence-инструменты и evidence)

- `plans/features/smart-execution-reliability-01/evidence/postdeploy/live/harness/smart_live_canary.py` (v1.5.0)
- `plans/features/smart-execution-reliability-01/evidence/postdeploy/live/harness/fc_live_canary.py` (v1.5.0)
- `plans/features/smart-execution-reliability-01/evidence/postdeploy/live/harness/README-*.md` (2 файла)
- `plans/features/smart-execution-reliability-01/evidence/postdeploy/live/wave-s12-2.58.254/**` (новый каталог)
- `plans/features/smart-execution-reliability-01/evidence/exp-e/dod-b-2026-11-27.md` (+ `.json`)
- `plans/features/smart-execution-reliability-01/plan.md` §14 (запись о binding — после review)
- `plans/backlog.md` — только закрытие/аннотация уже существующих ключей (§6.1), без новых

**Запрещено трогать:** любой `services/**`, `config/**`, `web/**`, `migrations/**`, продуктовые
`tests/test_*`; `plans/progress_scope.json`; карты требований (status меняет PM-binding, не волна);
`plans/workflow_state.md` (Orchestrator); MOD-ACL-файлы `services/prompt_text.py`,
`services/chat_access.py`, `services/roles.py`, `services/telegram_send.py`; ветки/чекауты других эпиков.

### 3.3 Зависимости

1. **Прод read-only** `10f389d74` (SSH по fail2ban-этикету: 1 recon + 1 основной прогон,
   не чаще ~1 коннекта/мин, без поллеров). Никаких записей в PG (только `readonly=True` SELECT),
   никаких DDL, никаких Telegram-отправок (StubBot/temp SQLite).
2. **Provider-бюджет:** жёсткий кап (E1 ≤4 вызова, E2 ≤26) и один предварительный пробный вызов;
   при `402 insufficient_balance` генеративные под-проверки паркуются с этим точным блокером.
3. **Один независимый Reviewer** (read-only, не правит harness/карты).
4. **Не зависит** от MOD-ACL и от активного релиз-поезда (после 2.58.254 полос нет).

## 4. Тест-план и дискриминирующие проверки

Общие правила: проверки **не тавтологичны** — каждая должна падать на базе с прежним поведением
(2.58.71/legacy-каппы или scripted-обрыв) и проходить на 2.58.254; evidence_class
(`production`/`plumbing`) фиксируется как есть и не повышается; «не наблюдалось» пишется честно.

| Строка | Проверки (дискриминатор) |
|---|---|
| `SXR-L1-01` | (1) `effective_config` на 2.58.254: `budget_gate.budgets_enabled(chat)` для реальных чатов → false; `resolve_chain_limits(...).as_meta()` → `enforce=false`, все объёмные капы 0; env `TOOL_CHAIN_LIMITS_ENABLED=1` сам по себе **не** включает enforcement. (2) `control_loop_off` (scripted): rounds>4, calls>6, 3-в-одном, `metered==total`, нет `chain_*`. (3) **новое** `control_loop_off_provider`: реальный провайдер, промпт-инструкция на 7 разных read-only вызовов; те же assert'ы + `not degraded` + финальный текст. (4) `caps_on_and_override`: ON → капы появляются и `max_same_call` отклоняет повтор. Дискриминатор: на legacy-линии (4 раунда/2 за раунд/6 всего) (3) падает на `rounds>4` |
| `SXR-L4-01` | (1) `local_source_read` как сейчас (identity/commit/`network_calls=0`). (2) **новое** `local_source_answer_use`: после чтения собрать реальный L2 evidence-pack и Writer-payload (capture-double) → фрагмент чтения присутствует в payload и в доставленном тексте. (3) **новое** `local_source_mismatch`: checkout с другим SHA → payload сообщает свой commit и **не** заявляет `verified_running`/deployed SHA. Дискриминатор: (2) падает, если результат выпал из payload; (3) падает, если чужой checkout выдан за работающий код |
| `SXR-L8-01` | Read-only rollup по I1–I6, каждый — с фактом по своей приёмке: I1 таблица попыток + пустой spool; I2 курсор/fresh rows/backlog (плюс тик 2.58.246); I3 `lesson_rejected` counts + `forbidden_effect` + контролируемая проверка валидатора (допустимый принят, запрещённый отклонён); I4 реестр `mca_events` reason codes, skip≠failure; I5 инциденты `asap8b01`/`qnd.event` — статус относительно текущих эпиков; I6 изоляция KNN по chat scope (без роста `k_last`). Дискриминатор: свод падает, если для любого I нет своего факта (не «строка VERIFIED» как аргумент) |
| `SFC-5-10` | Прочитать **реальные** сохранённые `limits.factcheck_*` (bot_settings + per-chat override через read-only PG), резолвнуть при effective OFF и прогнать `run_retrieval` с scripted-агрегатором (6 запросов) на этих лимитах → `queries_attempted == planned`, `budget_seconds is None`, `stop_reason != budget_exhausted`; тот же набор при ON + сохранённом override → лимит применяется. Дискриминатор: на legacy-каппах OFF-прогон обрывается раньше |
| `SFC-12-07` | A (обычная проверка завершается быстро) + B (сложная при OFF идёт за прежние пределы: controlled retrieval + один реальный прогон, если провайдер доступен) + C (ON: фабричные 120/600/24/64/100000/20/32 вместо скрытых старых) + D/E (сохранённая настройка применяется; при OFF не продолжает enforcement) + F (>8000 симв. evidence доступно аналитику) + G (>8 существенных частей не теряются) + H (>4 результатов не уничтожаются) + I (продолжение после порции реально доступно) + J (физический предел модели/источника обработан корректно). Дискриминатор: F/G/H/I сверяют длины/счётчики на реальных билдерах с фиксированным входом — скрытый cap их валит |
| `SFC-13-03` | Controlled различимость 7 состояний на deployed `classify_retrieval`/`evidence_diagnostics` + читать production-journal за 7 дней по factcheck-строкам: показать реально встречавшиеся состояния, остальные — `not_observed`. Assert: `deadline_exceeded` не универсален; частичный результат не помечен технической аварией; отдельного аналитического раздела нет. Дискриминатор: если бы `deadline_exceeded` был универсальным, real-run view пометил бы им sufficient-evidence прогон |
| `SFC-14-03` | Сквозной фактчек на 2.58.254: 1 проверяемый subject, **2 независимые формулировки** + 1 обычная проверка на отсутствие деградации; verdict с evidence rows, ответ доставлен (анализ документа, Telegram 0), ledger-строка, 0 записей в историю чатов. Не повторять массово ради «идеального» ответа. При 402 — строка остаётся REVIEW с точным внешним блокером |
| `EXP-E-DOD-B-01` | Read-only измерение на 2.58.254 (с 2.58.246 прошло ≥24 ч): завершённые/проваленные jobs, `batches_run`, throughput, доля `truncated_reasoning`, продвижение курсора, fresh rows при отстающем хвосте, счётчики на attempt, durable-курсор через реальные рестарты (.246→.247→.248→.253→.254). Плюс уже доказанное детерминированное восстановление. **Не** заявлять полный дренаж 2M-хвоста (обычная эксплуатация, не критерий приёмки); терминальные failed-счётчики — `not_observed`, если не случились (в тексте приёмки их нет) |

Гарантии безопасности прогона: PG — только `SELECT` в `readonly=True`; Telegram — StubBot;
SQLite — temp-копия; провайдер — явный `--allow-provider-calls` с капом; после прогона удалить
временные файлы на сервере (правило «не срать на production»), в evidence оставить компактный
JSON/хеши, не копии БД.

Локальная подготовка: `--self-test` (offline, без БД/сети) из worktree релиз-линии
`release/mod-acl-egress-2.58.254`; preflight harness'а требует именно deployed/release-дерево.

## 5. Форма релиза

- **Продуктовых изменений нет** → нет бампа версии, нет деплоя, нет DDL, нет рестарта.
  Прод остаётся 2.58.254; окно наблюдения — уже идущая эксплуатация.
- Коммиты: harness v1.5.0 + evidence-волна + `plan.md` §14 (всё на `master`, docs/evidence).
- Независимый review → `wave-s12-2.58.254/review-*.md` с вердиктом по каждой строке
  (VERIFIED / остаётся REVIEW с точной причиной).
- PM-binding: строкам, получившим факты, ставится VERIFIED с `deployed_commit=10f389d74`,
  `bound_from_candidate` сохранён; `deployed_version=2.58.254` в row evidence.
- Гейты после binding: `review S12/S14/S17` и `release` должны уйти с 34/13/32 в 0 по классу
  «postdeploy-only REVIEW» (остаются только известные cross-map «no mandatory rows»).
- Известное ограничение модели гейта: `release` требует `candidate == deployed`, поэтому
  map-level candidate остаётся `0e4a144d`, а наблюдение на `10f389d74` фиксируется в row evidence
  (прецедент `SFC-12-09`, plan §13). Force/подмена SHA не применяются.
- Если часть строк останется внешне заблокированной (402) — эпик переводится в
  `delivered_awaiting_evidence` с точным перечнем запаркованных проверок; очередь продолжается,
  эпик не держит полосу и не требует owner QA.

## 6. Что уже доказано на deployed (переиспользование, не новая работа)

| Строка | Переиспользуемо | Чего переиспользование не покрывает |
|---|---|---|
| `SXR-L1-01` | effective budget-состояние: `flags.budgets_enabled=OFF` (2.58.247 review r1), Settings 477 с неизменным digest и 0 обновлений в окне 2.58.254 | сам control-loop на реальной модели; код loop изменился на 352 строки |
| `SXR-L4-01` | локальное чтение/identity/`network_calls=0` на той же identity-модели | answer usage и mismatch; без прогона это остаётся RFL |
| `SXR-L8-01` | I1/I2: spool и курсор/fresh rows, тик 2.58.246 (cursor +100, backlog −1440) | I3/I4/I5/I6 — read-only фактов нет |
| `SFC-5-10` | OFF-контракт и фабричные ON-значения как plumbing на реальных effective-настройках | исполнение штатного пути с **сохранённым** старым бюджетом при OFF |
| `SFC-12-07` | A и весь A–J контракт как plumbing | production B–J |
| `SFC-13-03` | различимость 7 состояний как plumbing; реальные классификации провайдерских сбоев в embedding-контуре (2026-11-22) | production-метрики именно фактчека |
| `SFC-14-03` | clean smoke 2.58.236 (11 вызовов, `supported/current`, 0 записей) | новые формулировки и отсутствие деградации обычной проверки на 2.58.254 |
| `EXP-E-DOD-B-01` | детерминированное восстановление reasoning-only/length; 2 прохода и throughput 60→327 | измерение после 2.58.246 и durable-курсор через рестарты |

**Честный вывод:** закрыть что-либо «привязкой без нового наблюдения» нельзя — независимый
Reviewer уже отказал этим строкам на 2.58.236, а деплой-линия с тех пор изменилась. Минимум —
один прогон на текущих байтах.

### 6.1 Уже существующие backlog-ключи, которые закрывает инкремент (без дублей)

`S12-R1-N01` (stale baseline k3 → 2.58.254), `S12-R1-N02` (L4 answer/mismatch), запись
«L1 production control loop», «L8 I3/I5/I6», «FC B–J и production metrics», `S12-R1-N03`
(SFC-14-03 formulations), `S12-R1-N04` (пустые `run_assertions`), `S12-R1-N05` (traceback harness'а).
Experience не дублируется: действует `BL-E503-EXP-AMENDMENTS`, `EXP-E-B03-N01..N03`, `EXP-E-R1-N02..N07`.

## 7. Заблокированные кандидаты и следующий разблокирующий факт

| Кандидат | Блокер | Следующий реальный факт |
|---|---|---|
| Генеративные под-проверки (`SFC-14-03`, B в `SFC-12-07`, answer-use в `SXR-L4-01`) | внешний баланс LLM-провайдера; исторически `402 insufficient_balance` (nano-gpt), сейчас в проде идут вызовы с `400 truncated_reasoning` | один bounded пробный provider-вызов в начале волны: 200 → проверки идут; 402 → строки паркуются с этим блокером, остальные закрываются |
| `SXR-L1-01` (production, реальная модель) | нужен контролируемый промпт на 7 разных read-only вызовов; модель не обязана вести себя так естественно | прогон `control_loop_off_provider` на 2.58.254 с капом 1 вызов; при отказе модели — честный `not_observed`, scripted-контроль остаётся |
| `SXR-L8-01` I3/I5/I6 | read-only факты в PG/логах; для I3 нужен хотя бы один допустимый/запрещённый кейс в окне | один read-only SELECT-прогон + контролируемая проверка валидатора (без провайдера) |
| `EXP-E-DOD-B-01` | нет артефактов после 24.11 | read-only измерение сейчас: ≥24 ч после 2.58.246 уже прошло |
| `SFC-13-03` (production provider failure) | естественный сбой провайдера нельзя провоцировать | journal-scan за 7 дней; при отсутствии — `not_observed`, различимость остаётся доказанной controlled-проверкой |
| Любые правки продукта | нет подтверждённого дефекта; всё уже задеплоено | только если волна найдёт реальную регрессию (тогда — обычный corrective с review/деплоем) |

## 8. Риски дублирования с новыми механизмами MOD-ACL

1. **Prompt-text choke point** (`services/prompt_text.py`: `TextScope`, `guard_view/guard_edit`):
   harness не строит собственных prompt-билдеров и не обходит guard; скриптовые промпты идут
   через существующий путь. Никаких новых квот/обрезок инструкций не вводить.
2. **Единый предикат привилегий** (`chat_access.is_global_admin` → `roles.is_effective_global_admin_role`):
   если harness нужен «админский» чат/доступ — только этот предикат; второй проверки не создавать.
3. **Egress-чокпоинт** (`telegram_send` + `log_ring.sanitize`): волна **не отправляет** сообщений
   (StubBot, temp SQLite). Если evidence-лог требует редактирования секретов — только
   `log_ring.sanitize`, не второй санитайзер; секреты в evidence не попадают.
4. **Бюджеты**: только `budget_gate.resolve_budgets/budgets_enabled` + `tool_loop.resolve_chain_limits`.
   Свой резолвер/свои константы «эффективной конфигурации» — запрещены (иначе проверка перестаёт
   быть проверкой прода).
5. **Источник кода**: только реальный `read_source_code`/SourceReader-identity. Отдельный
   «читатель файлов» для L4 запрещён.
6. **FC-метрики**: только существующие `classify_retrieval`/`evidence_diagnostics`/stop-reason.
   Новые коды причин и второй аналитический раздел запрещены (это прямо в приёмке SFC-13-03).
7. **Rollup L8**: один evidence-файл со ссылками на существующие I1–I6, не второй свод.

## 9. Компактный handoff

- **Строки:** `SXR-L1-01`, `SXR-L4-01`, `SXR-L8-01`, `SFC-5-10`, `SFC-12-07`, `SFC-13-03`,
  `SFC-14-03`, `EXP-E-DOD-B-01` (80 записей REVIEW → 0 при успехе).
- **Пользовательский итог:** бот больше не обрывает длинную цепочку проверок на середине, отдаёт
  честный частичный ответ и не возвращает старые скрытые лимиты факт-чека при выключенных бюджетах.
- **Контракт/приёмка:** §4 (по строке, с дискриминаторами); evidence_class не повышается.
- **Candidate base:** прод `10f389d74` (`release/mod-acl-egress-2.58.254`); map-level candidate
  остаётся `0e4a144d` для гейтов; row evidence несёт `deployed_commit=10f389d74`.
- **Write scope:** §3.2 (только harness под `plans/...`, evidence-волна, `plan.md` §14 после review).
- **Зависимости:** прод read-only + fail2ban-этикет; bounded provider; один независимый Reviewer.
- **Не трогать:** продукт/тесты/миграции/настройки/PG-write; `progress_scope.json`, карты,
  `workflow_state.md`; `prompt_text.py`, `chat_access.py`, `roles.py`, `telegram_send.py`.
- **Open IDs:** `S12-R1-N01..N05`, «L1 production control loop», «L8 I3/I5/I6»,
  «FC B–J и production metrics», `EXP-E-DOD-B-01`, `BL-E503-EXP-AMENDMENTS` (dedup-указатель).

## 10. Следующее реальное действие Orchestrator

1. Если приоритет очереди не менялся — допустить `S12-WAVE-258254` как отдельный evidence-инкремент
   (две полосы, один review) и **не** открывать новых задач/гейтов.
2. Builder-роль: harness v1.5.0 (E1/E2) + `--self-test` на worktree релиз-линии.
3. DevOps-роль: два bounded read-only прогона на `10f389d74` (по одному на harness) + один
   read-only Experience-замер; временные файлы удалить, в evidence — компактный JSON/хеши.
4. Reviewer: независимый артефакт по каждой строке; PM-binding и перезапуск гейтов — после него.
5. Если провайдер отдаёт 402 — E2-генеративные под-проверки паркуются, E1 и provider-free часть
   E2 закрываются, эпик переводится в `delivered_awaiting_evidence`.
