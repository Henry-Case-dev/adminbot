# FC-TRUST-01 — S0/S6 evidence increment + FCT-222 (2026-11-29)

**Назначение.** Закрыть доказательные пробелы 12 REVIEW-строк без Approved-вердикта
(`NO_APPROVED_VERDICT`) и `ACCEPTANCE_NOT_COVERED` (`FCT-222`) на фактических
deployed-байтах **2.58.275**. Продукт не менялся: все прогоны выполнены на
байтах прода, мутации — временные, с откатом и проверкой sha256.

- Прод: **2.58.275**, `release/2.58.275` tip **`8daef97c8`**, tree `087b8888`.
- Worktree: `feat/fct-s0-s6-evidence-2026-11-29`, база **`07eb6302d`**
  (deploy-tip того же релиза; `git diff 8daef97c8 HEAD -- services handlers web
  config tests` пуст).
- Карта и статусы **не менялись**. Ни одна строка не переведена в VERIFIED.
- Деплой не выполнялся. Запись в прод отсутствует (только read-only чтения).

## 0. Коррекция базы (обязательно к прочтению)

Исходное назначение «база `baec03ba2`, продуктовые байты = 2.58.275» было
неверным: `baec03ba2` — docs-срез на `master`, продуктовый код которого —
2.58.111. Подробности, команды и хеши: [`base-correction.md`](base-correction.md).
После `git reset --hard 07eb6302d` **все** прогоны этого инкремента выполнены на
2.58.275; на старой базе не запускался ни один тест.

## 1. Итог по строкам (13)

`EVIDENCE_COMPLETE` — доказано то, что требует acceptance, в пределах
`live_required=false`; `PARTIAL` — доказана часть, остаток назван точно;
`NOT_MEASURED` — нет ни одного измерения.

| req_id | Acceptance (смысл) | Прогон / наблюдение | Результат | Остаток / вывод |
|---|---|---|---|---|
| FCT-011 (L00033) | 4 внешние ссылки — контрольная база, не whitelist и не готовый ответ; без них материал находится по смыслу | `probes/test_fct_s0_s6_evidence.py::TestFCT011ControlBase` — 3 теста | 3 passed, rc=0: в продукте нет ни одной из 4 ссылок/их id; запрос `«правительство перенесло новогодние каникулы февраль 2027 года»` (sha16 `813933872ecbde92`) даёт материал на `example.org`; off-topic страница не публикуется; M1/M2 → RED | **EVIDENCE_COMPLETE**. Живой провайдер не вызывался (live_required=false). |
| FCT-011 (L00034) | то же | то же | 3 passed | **EVIDENCE_COMPLETE** (общее acceptance, та же контрольная база). |
| FCT-011 (L00035) | то же | то же | 3 passed | **EVIDENCE_COMPLETE**. |
| FCT-011 (L00036) | то же | то же | 3 passed | **EVIDENCE_COMPLETE**. |
| FCT-011 (MAN-FCT-11) | то же | то же | 3 passed | **EVIDENCE_COMPLETE**. |
| FCT-135 | новое доказательное разделение не разрушает разрешение контекстной цели и Reply/YouTube/Vision | `test_fc_trust_target.py` 30; `test_evol_reply_context_integrity_seam.py` 55; `test_evol_reply_context_consumers.py` 53; `test_native_reply_media_context_round1024.py` 24; `test_evol_rc_accept_fixes.py` 15 | **177 passed, rc=0** на deployed-байтах | **EVIDENCE_COMPLETE**. Живые Reply/YouTube/Vision с реальными провайдерами не перезапускались (не требует acceptance; live_required=false). |
| FCT-136 | подтверждённые части p0-factcheck-post-release и FC-R1 стабильны; изменённые контракты — независимая повторная проверка | `test_factcheck_p0_fc.py` 37; `test_factcheck_fc_r1_fix.py` 25; `test_factcheck_post_release_w1.py` 38; `w2.py` 12 | **112 passed, rc=0** | **PARTIAL**: стабильность на deployed-байтах доказана; «независимая повторная проверка изменённых контрактов» — свойство ревью, здесь не производится (Approved-вердикта у строки нет). |
| FCT-194 | effective конфиг, провенанс, доступы, панели Статуса/Аналитики показывают фактические прогоны и агрегаты; бизнес-логика не в UI | read-only прод: `summarize_factcheck_aggregates` на реальной БД; HTTP без initData; клиент панели | Реально: **29 прогонов/30д**, вердикты `{insufficient 20, mixed 8, refuted 1}`, 88 evidence-строк, tf3=29; `/api/factcheck/temporal/aggregate` и `/runs` → **401**; UI (`web/app.js:28206`) только форматирует ответ эндпоинта | **PARTIAL**: живой рендер панели — S7-линия; реального v2-прогона после деплоя нет (последний 2026-11-21), поэтому `execution_status/execution_cause` в реальном агрегате = `null`. |
| FCT-211 (L00008) | до реализации проверены HEAD, worktrees, локальный план, активные настройки, deployed SHA; прежние обязательства переиспользованы | `support/fct211-snapshot.json` (26 worktrees, HEAD, plan sha256 `f934e788…`, 16 explicit settings-строк, deployed `8daef97c8`/tree/version/unit/disk) + reuse-маппинг | Снимок фактического состояния полный | **PARTIAL**: снимок снят 2026-11-29 **после** реализации; тайминг «до реализации» подтверждается только датированной S0-трассой 2026-11-28. |
| FCT-211 (MAN-FCT-06) | то же | то же | то же | **PARTIAL** (то же основание). |
| FCT-317 | длина ответа, бюджет поискового доказательства и антиспам — отдельные измеряемые настройки; защиты не сняты | `probes/test_fct_s6_settings_admin.py::TestFCT317SeparateSettings` — 5 тестов | 5 passed: три разных ключа (`int/float`, per_chat, не тумблеры); `FactcheckLimits` читает только бюджетные ключи; cooldown 2с: claim→false→true; `search()` вернул 5027 символов при `max_symbols=10`; `{max_symbols}`→1234; live: 8000/300/100000 explicit | **EVIDENCE_COMPLETE**. Контекст: `flags.budgets_enabled=false` (явно, прод) — бюджетная семья не применяется по замыслу master-флага; это не смешивает три оси. |
| FCT-906 | для каждого лимита админка показывает реальное effective-значение, источник наследования и влияние; без пустых тумблеров и OFF/SHADOW/ON | `...::TestFCT906AdminEffectiveState` — 2 теста + 1 репро | 2 passed: `/api/config` отдаёт `effective_value` (4321/120.0), `source` (`global`/`default`), `eff.status`, `per_chat=true`; OFF/SHADOW/ON нет. Репро: при master OFF `eff.status="active"`, а рантайм `search_text_chars=None` | **PARTIAL**: влияние master-рубильника не отражается per-key (репро в `raw/green-probe-s6…`); живой рендер не выполнялся. |
| FCT-222 | техническая неполнота, содержательное опровержение, конфликт источников, логическое доказательство и неизвестность различаются от хранения до текста | `...::TestFCT222FiveDistinctions` — 2 теста | 2 passed: 5 состояний, 2 durable-носителя (event `entity_ids` + `mca_factcheck_runs`), 5 разных пользовательских заголовков после чтения из БД; M3/M4 → RED | **EVIDENCE_COMPLETE** (детерминированно). В проде нет post-deploy factcheck-прогонов: 16 событий `factcheck_claims` все старше кода execution-оси, код `execution_status/proof_basis` в них отсутствует — живая эмпирика по этой оси **не измерена**. |

## 2. Что именно доказано по FCT-222

| Класс | Durable-хранение | Пользовательский текст |
|---|---|---|
| техническая неполнота | event: `execution_status=technical_unverified`, `execution_cause=provider_error`; run: `insufficient_evidence` | «Проверка не завершена: поиск недоступен» |
| содержательное опровержение | run: `factual_verdict=refuted`; event: `complete` | «Не подтверждается» |
| конфликт источников | run: `mixed` (две стороны в parts); event: `complete` | «Подтверждается частично» |
| логическое доказательство | event: `proof_basis=logical`; run: `supported` + `basis` в `verdict_uncertainty` | «Подтверждается» |
| неизвестность | event: `execution_status=unknown`; run: `insufficient_evidence` | «Недостаточно данных для проверки» |

Пять заголовков попарно различны; внутренние коды (`provider_error`,
`proof_basis`, `factual_verdict`) в текст не попадают. Различение
«логическое доказательство» держится на `basis`: без него верхний `supported`
с неполными частями понижается до `insufficient_evidence` (проверено в тесте).

## 3. Прогоны (все на 2.58.275, rc=0)

| Файл | Тестов | Лог |
|---|---|---|
| `tests/test_fc_trust_target.py` | 30 | `raw/s0-test_fc_trust_target.txt` |
| `tests/test_evol_reply_context_integrity_seam.py` | 55 | `raw/s0-test_evol_reply_context_integrity_seam.txt` |
| `tests/test_evol_reply_context_consumers.py` | 53 | `raw/s0-test_evol_reply_context_consumers.txt` |
| `tests/test_native_reply_media_context_round1024.py` | 24 | `raw/s0-test_native_reply_media_context_round1024.txt` |
| `tests/test_evol_rc_accept_fixes.py` | 15 | `raw/s0-test_evol_rc_accept_fixes.txt` |
| `tests/test_factcheck_p0_fc.py` | 37 | `raw/s0-test_factcheck_p0_fc.txt` |
| `tests/test_factcheck_fc_r1_fix.py` | 25 | `raw/s0-test_factcheck_fc_r1_fix.txt` |
| `tests/test_factcheck_post_release_w1.py` | 38 | `raw/s0-test_factcheck_post_release_w1.txt` |
| `tests/test_factcheck_post_release_w2.py` | 12 | `raw/s0-test_factcheck_post_release_w2.txt` |
| `tests/test_fc_trust_retrieval.py` | 70 | `raw/s6-test_fc_trust_retrieval.txt` |
| `tests/test_fc_trust_s6_aggregates.py` | 9 | `raw/s6-test_fc_trust_s6_aggregates.txt` |
| `tests/test_fc_trust_s6_aggregate_api.py` | 9 | `raw/s6-test_fc_trust_s6_aggregate_api.txt` |
| `tests/test_fc_trust_s6_run_link.py` | 7 | `raw/s6-test_fc_trust_s6_run_link.txt` |
| `tests/test_fc_trust_verdict.py` | 24 | `raw/s6-test_fc_trust_verdict.txt` |
| `tests/test_fc_trust_render.py` | 35 | `raw/s6-test_fc_trust_render.txt` |
| probes S0 (`FCT-011`, `FCT-222`) | 5 | `raw/green-probe-s0-fct011-fct222.txt` |
| probes S6 (`FCT-317`, `FCT-906`) | 8 | `raw/green-probe-s6-fct317-fct906.txt` |

Итого: **443** существующих теста + **13** проб, все green на deployed-байтах.
Команда: `python -m pytest <file> -q -p no:cacheprovider` из корня worktree,
`PYTHONDONTWRITEBYTECODE=1` (в дереве не остаётся `__pycache__`).

## 4. Мутации (RED + откат)

6 мутаций, каждая — на ключевой шов, каждая дала RED и откатена с проверкой
sha256. Подробности: [`mutations.md`](mutations.md); логи `raw/red-m*.txt`.

## 5. Read-only прод

`raw/prod-readonly-snapshot-2026-11-29.txt`: HEAD `8daef97c8`, tree `087b8888`,
release.json, unit active, NRestarts 0, schema v50, 43G свободно, healthz 200,
aggregate/runs без initData → 401, 16 explicit factcheck-настроек, 0 chat-override,
29 прогонов/30д, 57 всего (`tf1 23 / tf2 2 / tf3 32`). Пользовательские тексты и
секреты не выводились: только агрегаты, коды и имена ключей.

## 6. Что осталось непроверенным и почему

1. **FCT-136** — независимая повторная проверка изменённых контрактов: это
   обязанность Reviewer, не Builder; строка без Approved-вердикта.
2. **FCT-194 / FCT-906** — живой рендер панели Статуса/Аналитики: S7-линия
   (браузерные проверки), здесь read-only API/БД. Реальный v2-прогон после
   деплоя не выполнялся: это запись в прод и Telegram-отправка, запрещено
   рамками инкремента.
3. **FCT-211** — снимок 2026-11-29 не может доказать «до реализации»; тайминг
   держится на датированной S0-трассе 2026-11-28.
4. **FCT-222 (live)** — в проде нет post-deploy factcheck-прогонов (последний
   2026-11-21, `tf3`), поэтому durable-коды execution-оси в реальных событиях
   отсутствуют; доказательство детерминированное на deployed-байтах.
5. **FCT-906** — найдено расхождение (репро, не правка): при
   `flags.budgets_enabled=false` админ-мета бюджета остаётся `active`, хотя
   рантайм бюджет не применяет. Требуется per-key честный показ влияния.

## 7. Cleanup

Временные скрипты и SSH-клиент жили вне репозитория
(`%TEMP%\opencode\fct-prod\`) и удалены после прогонов; worktree сохранён,
`git status` — только этот evidence-каталог. Продуктовые файлы не изменены
(`git diff` пуст), `__pycache__`/`.pytest_cache` не создавались.

## 8. F-E1: устранение blind probe по результатам review r1

Исправлен только evidence probe `probes/test_fct_s0_s6_evidence.py`; `review-r1.md`
и продуктовые файлы не менялись.

- `REPO` исправлен с `parents[5]` (каталог `plans`) на `parents[6]` (корень
  worktree). Добавлены обязательные проверки структуры для `services`,
  `handlers`, `config`, `web`, `tools`, `SmartModule`; неверный корень или
  отсутствующий каталог теперь немедленно роняет пробу.
- Сканирование охватывает runtime-каталоги `services/`, `handlers/`, `config/`,
  `web/`, `tools/`, `SmartModule/`; исключаются `.git`, `plans`, `WorkspaceData`,
  `node_modules`, кэши и virtualenv. Скан прочитал **586** файлов, включая
  `tools/` и `SmartModule/`; sentinel `limits.factcheck_search_text_chars` в
  реальном `services/factcheck_planner.py` проверяет, что читается содержимое,
  а не только структура.
- RED-репро: временная ссылка
  `https://tass.ru/obschestvo/28300527` в `services/factcheck_planner.py` была
  найдена как `services\\factcheck_planner.py / 28300527`; probe завершилась
  **rc=1**. Файл восстановлен через `git checkout --`, SHA-256 до/после:
  `ec49ca27fe14a4745fe0ededf7947b3b7335d1336274ea8e977394a8f9a08c3c`.
- GREEN после отката: контрольных маркеров `[]`, **rc=0**. Полный S0 probe
  (`FCT-011` + `FCT-222`) — **5 passed**, S6 probe (`FCT-317` + `FCT-906`) —
  **8 passed, 1 warning**, exit-коды **0/0**, всего **13/13**.
- Обновлены raw-логи `green-probe-s0-fct011-fct222.txt`,
  `green-probe-s6-fct317-fct906.txt`, а также отдельные F-E1 RED/GREEN логи.
  Временная мутация не осталась в рабочем дереве.
