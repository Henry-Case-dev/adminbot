# P0-EMBED-503-FAILOVER - postdeploy corrective, независимое ревью r1

- Задача: `p0-embed-503-failover`; owner input `plans/owner_inputs/2026-11-22-p0-embed-postdeploy-corrective.md` (sha256 `034360070dd14438a3f6a6afdcf23a3b7e5def9149cccc501a0894702a7fa3ec`).
- Base/deployed: `d86bf66d408266c928e24714c2f5779a4ddf8ebe` (2.58.230, `release/p0-embed-503-failover-2.58.230`).
- Код-кандидат: `7171a227d93fdb990c591a65fc0a33bd110ce092`; tip `fe5ab2c5ebda9fc1a174f97c90647fa7a502dc9e` (`fix/embed-postdeploy-park`; tip добавляет только evidence `postdeploy-fix.md`).
- Дата ревью: 2026-11-22, локально 09:59 +12:00. Ревью независимое; продукт/тесты/карта/очередь/деплой не менялись. Production/SSH/LLM не вызывались.
- Скоуп кандидата: только `services/embedding_control_plane.py` (+253/-28), `tests/test_p0_embed_503_failover.py` (+324/-4), evidence. Config/DDL/UI/APP_VERSION/model/indexes не менялись.

## 1. Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.** Подтверждённый D1 закрыт, D3 закрыт, D2 реализован и проверен в границах заявленного probe-контракта. Production smoke остаётся внешней deploy-проверкой; `apinet` 503 и фактический Google 429 - внешние ограничения, не объявлены исправленными.

D1: при наличии другой **сконфигурированной** ноги 5xx/timeout паркуется и исключается сразу, даже если альтернатива сейчас непригодна; single-credential pool сохраняет bounded retry текущей операции и паркуется на терминале. D2: только P2-repair, одна попытка на группу за 900 с, `ignore_group_cooldown=True` только на один `acquire`, success снимает park существующим `set_group_state`, 429/5xx оставляют группу parked. D3: при отсутствии usable credential ожидается минимальная реально заблокированная группа, а не здоровая `pool[0]`; спина нет. Ограничение N01: probe не обходит credential cooldown, поэтому после 429 spend в том же процессе восстановление до 00:05Z всё ещё требует рестарта/истечения cooldown; post-deploy сценарий работает, т.к. рестарт очищает in-memory health.

```json
{
  "artifact": "P0-EMBED-503-FAILOVER postdeploy fix review r1",
  "task": "p0-embed-503-failover",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "base": "d86bf66d408266c928e24714c2f5779a4ddf8ebe",
  "base_version": "2.58.230",
  "candidate_branch": "fix/embed-postdeploy-park",
  "candidate_code": "7171a227d93fdb990c591a65fc0a33bd110ce092",
  "candidate_tip": "fe5ab2c5ebda9fc1a174f97c90647fa7a502dc9e",
  "owner_input_sha256": "034360070dd14438a3f6a6afdcf23a3b7e5def9149cccc501a0894702a7fa3ec",
  "scope_files": [
    "services/embedding_control_plane.py",
    "tests/test_p0_embed_503_failover.py"
  ],
  "product_scope_only_2_files": true,
  "ddl": 0,
  "new_flags": 0,
  "new_endpoints": 0,
  "app_version_unchanged": true,
  "config_handlers_web_model_indexes_unchanged": true,
  "ui_changed": false,
  "blocking_findings": 0,
  "nonblocking_findings": [
    "EMBED-POSTDEPLOY-R1-N01",
    "EMBED-POSTDEPLOY-R1-N02"
  ],
  "d1_early_return": "CLOSED",
  "d2_bounded_probe": "CLOSED_PER_STATED_PROBE_CONTRACT_WITH_N01_LIMITATION",
  "d3_no_spin": "CLOSED",
  "identity_msi_admission": "UNCHANGED; MSI suite 10/10",
  "tests": {
    "new_failover_suite": "19 passed (3.57 s)",
    "msi_suite": "10 passed (5.48 s)",
    "release_19_file_profile": "667 passed, 1 deselected pre-existing (66.72 s)",
    "evol010_plus_embed_meta_wire": "16 passed (3.82 s)",
    "red_on_base": "11 failed / 8 passed (candidate test file on d86bf66d4)",
    "py_compile": "rc=0",
    "git_diff_check": "rc=0",
    "pin_guard": "NOT_RERUN_UNCHANGED_SURFACE; builder evidence 856 passed / 4 same pre-existing IDs",
    "b1_b2_b3": "NOT_RERUN_UNCHANGED_UI; builder evidence 138/0, 92/0, 131/0"
  },
  "independent_probe": [
    "persisted spend-parked google groups -> load_group_states -> P2: primary 503 x1, google probe x1=200, group healthy, vectors returned, next P2 uses recovered fallback",
    "persisted daily_project kind -> same single-probe recovery",
    "P1 after primary park + blocked Google groups -> EmbeddingGroupCoolingDown, 0 additional HTTP, 0.0 s (no spin)",
    "P2 probe 5xx -> group stays parked; second P2 probes only the other parked group; after both non-due 0 HTTP",
    "no blocked groups + credentials parked -> EmbeddingNoUsableCredential, 0 additional HTTP"
  ],
  "production_smoke": "READY_FOR_DEVOPS_NOT_RUN_IN_REVIEW",
  "remaining_external": [
    "apinet 503 remains external and is not fixed",
    "Google actual 429/quota remains external",
    "live production smoke (real fallback -> vector row -> semantic KNN, backlog before/after) is post-deploy",
    "fallback route admission on the live generation must be confirmed by smoke; code/tests keep existing MSI admission unchanged",
    "full release gates (pin-guard, B1/B2/B3) must be re-run on the integrated release candidate"
  ]
}
```

## 2. Реальный D1 и точные последовательности

D1 подтверждён по исходникам base `d86bf66d4`: `_mark_transport_failure()` делал early-return `if not next_available and not excluded: return False`. Это условие проверяло **текущую пригодность** других credential'ов, а не факт их конфигурации. В прод-сценарии (primary + две Google-ноги, обе Google-группы spend-parked) primary после 503 оставался `healthy`, `_pick_credential()` снова выбирал его, и каждая logical operation тратила 4 попытки.

В кандидате (`services/embedding_control_plane.py:1769-1803`) при наличии **другой сконфигурированной** ноги отказавший credential сразу добавляется в `excluded` и паркуется через существующий `credential_health` (`HEALTH_COOLDOWN`, `_PROVIDER_UNAVAILABLE_COOLDOWN_S=60`). Для реально единственной ноги возвращается `deferred_park`; `embed()` паркует её на терминале (`:1635-1639`), после чего следующий logical request в окне cooldown не делает HTTP.

| Сценарий | Base `d86bf66d4` | Candidate `7171a227d` |
|---|---|---|
| 3 ноги, альтернативы временно непригодны (auth_failed/disabled/cooldown) | primary x4 -> `EmbeddingRetriesExhausted`; primary остаётся `healthy`; следующая операция снова 4 попытки | primary x1 -> park 60 s -> honest transport-терминал; следующая операция: 0 HTTP -> `EmbeddingGroupCoolingDown` при blocked-группах или `EmbeddingNoUsableCredential` при auth/disabled |
| 3 ноги, альтернатива usable | primary 503 -> fallback_1 200; primary паркуется после исключения | то же; primary исключён и припаркован сразу |
| реально единственная сконфигурированная нога, 5xx | 4 bounded попытки, park нет; следующая операция снова 4 попытки | 4 bounded попытки (ADR-1028-7 D2 сохранён), park на терминале; следующая операция 0 HTTP -> `EmbeddingNoUsableCredential` |
| 5xx primary при spend-parked Google-группах, P2 | primary x4 -> `deferred processed=0` | primary x1 -> park -> одна probe Google -> 200 -> векторы записаны |

Это подтверждено: RED на base `11F/8P` (включая `test_failed_primary_parks_when_alternatives_unusable[server_error|timeout]`, `test_single_credential_parks_without_cross_operation_spin`), GREEN 19/19, и независимым probe на persisted state (см. §5).

## 3. D2: bounded probe

Код:
- `QuotaGroupRegistry._group_probe_last` - in-memory throttle, как `credential_health`; `reset_runtime()` очищает; DDL/БД не добавлены (`:690-703`).
- `group_parked_kind()` читает существующий note `parked kind=<kind>`; `spend_parked()` = группа blocked + kind `spend|daily_project` (`:762-776`).
- `group_probe_due()` - не чаще `_GROUP_PROBE_INTERVAL_S=900` на группу (`:778-788`); `note_group_probe()` ставится **до** HTTP, поэтому 429/5xx тоже троттлятся.
- `PriorityScheduler.acquire(..., ignore_group_cooldown=True)` - только для одной P2-repair пробы; concurrency/AIMD соблюдаются (`:1018-1076`).
- `_pick_group_probe()` выбирает spend/daily-parked группу с healthy credential и не пробованную за интервал; `_attempt_group_probe()` делает ровно один scheduler-acquire и один logical probe-call; success -> `_on_success` + существующий `set_group_state(group, healthy, 0, "probe_ok")` (`:1677-1753`).
- 429/5xx -> группа остаётся parked, возвращается `None`, caller бросает `EmbeddingGroupCoolingDown`; 401/403 re-raise; code defect -> `EmbeddingCodeDefect` (`:1727-1743`).
- Probe только `Priority.P2_REPAIR` (`:1506`); P0/P1/P3 cooldown уважают. Второго breaker/менеджера нет.

Точные последовательности (persisted `exhausted` + `next_allowed_at=00:05Z` + note `parked kind=spend est=utc_day_end`):

| Сценарий | Base | Candidate |
|---|---|---|
| P2 backfill, Google live 200 | primary x4 -> `deferred processed=0` (при живом Google) | primary x1 (503) -> park -> ровно одна проба `google_free_1` 200 -> `probe_ok` healthy -> batch-векторы записаны; следующие P2 batches идут в fallback_1 |
| проба 5xx | не пробовалось | одна попытка; группа остаётся `exhausted`/parked; следующий P2 может probe-проверить **другую** parked-группу; после обеих non-due - 0 HTTP |
| проба 429 spend | не пробовалось | одна попытка; группа остаётся parked, credential cooldown; повтор не раньше 900 s/группу; при cooldown credential пробы нет |
| ежедневная `daily_project` | не пробовалось | тот же single-probe recovery |
| P0/P1/P3 | cooldown уважается | cooldown уважается; probe не запускается |

Проверка: `tests/test_p0_embed_503_failover.py` (19 passed), MSI 10/10, release profile 667 passed; независимый probe A/B/D (см. §5) на fake persisted `embedding_quota_state` с реальными `QuotaGroupRegistry`, `PriorityScheduler`, `EmbeddingExecutor`.

## 4. D3: отсутствие спина

Ветка "`_pick_credential()` вернул None, `excluded` пуст" раньше вызывала `scheduler.acquire(priority, pool[0].quota_group_id)`. Если `pool[0]`-группа здорова, acquire возвращал permit сразу, `continue` повторял цикл без HTTP и без терминала. Кандидат:
- если **все** группы здоровы, а usable-credential нет -> честный `EmbeddingNoUsableCredential` без acquire (`:1534-1543`);
- иначе `blocked = [group ...]`, выбирается **минимальная** по `next_allowed_at` заблокированная группа; `acquire` ждёт/бросает `EmbeddingGroupCoolingDown` по ней (`:1548-1557`), а не по здоровой `pool[0]`;
- при `max_wait_s=None` `PriorityScheduler.acquire` сразу бросает CoolingDown для blocked-группы; при `max_wait_s` - ждёт до дедлайна, без busy-loop.

Проверено: `test_single_credential_parks_without_cross_operation_spin`, `test_failed_primary_parks_when_alternatives_unusable` (второй запрос 0 HTTP), `test_group_probe_is_p2_only_and_single_attempt`, и независимый probe: P1 после парковки primary + blocked Google -> CoolingDown за 0.0 s, 0 дополнительных HTTP.

## 5. Независимые прогоны и RED

Рабочее дерево ревью: `WorkspaceData/worktrees/.../fix-embed-postdeploy-park...`, HEAD `fe5ab2c`, чисто; временный probe-скрипт удалён. Отдельный base-worktree `d86bf66d4` создан и удалён после RED.

1. `python -m pytest tests/test_p0_embed_503_failover.py -q -p no:cacheprovider --timeout=180` -> **19 passed**.
2. `python -m pytest tests/test_p0_embed_admission_msi.py -q -p no:cacheprovider --timeout=180` -> **10 passed**.
3. 19-файловый release-профиль (те же 19 файлов, `--deselect tests/test_graphrag_rebuild_asap32.py::test_not_serviceable_warning_coalesced`) -> **667 passed, 1 deselected, 1 warning, 66.72 s**.
4. `python -m pytest tests/test_evol010_embedding_defects.py tests/test_embed_meta_wire.py -q ...` -> **16 passed**.
5. RED: в отдельном worktree на base `d86bf66d4` подменён только test-file на candidate-версию; `python -m pytest tests/test_p0_embed_503_failover.py -q` -> **11 failed, 8 passed**. Падения: single-credential park; failed-primary park (server_error/timeout); parked-primary probe; recovered fallback; group probe recover/5xx/429; P2-only single attempt; alternatives-unusable text-only; probe backfill. Это дискриминирующий RED по поведению, не по отсутствию констант.
6. `python -m py_compile services/embedding_control_plane.py tests/test_p0_embed_503_failover.py` -> rc=0; `git diff --check` -> rc=0.
7. Независимый probe на persisted fake `embedding_quota_state` + реальные registry/scheduler/executor:
   - `spend`-parked google groups -> `load_group_states` -> P2: `['k-primary','k-fb1']`, google_free_1 healthy/probe_ok, vectors returned; next P2 `['...', 'k-fb1']`;
   - `daily_project` - тот же результат;
   - P1 после primary park + blocked Google -> CoolingDown, 0.0 s, 0 extra HTTP;
   - probe 5xx -> parking сохраняется; второй P2 probes only the other group; после обеих non-due - 0 HTTP;
   - no blocked groups + parked credentials -> NoUsable, 0 extra HTTP.
8. Scope: `git diff --name-status d86bf66d4..7171a227d` = только `services/embedding_control_plane.py` и `tests/test_p0_embed_503_failover.py`; `git diff --name-status 7171a227d..fe5ab2c` = только `plans/.../postdeploy-fix.md`. Config/DDL/UI/APP_VERSION/model/indexes отсутствуют.

Не запускались повторно (честно): pin-guard 24 файла и B1/B2/B3 - изменённая поверхность их не включает (service/test only; UI/routes/pins не менялись); builder evidence на этом кандидате: 856 passed / 4 same pre-existing IDs, B1/B2/B3 138/0, 92/0, 131/0. Их нужно перепрогнать на интегрированном release-кандидате перед deploy. Мутации M1/M2/M3 не перезапускались (reviewer не мутирует продукт); их дискриминация подтверждена base RED и проверкой assertions.

## 6. Production smoke plan (не выполнялся; внешняя проверка DevOps)

После deploy/рестарта:

1. Проверить deployed SHA, `APP_VERSION`, один процесс, `/healthz`; рестарт обязателен, потому что `credential_health` - in-memory и именно рестарт снимает day-long credential cooldown.
2. `embedding_quota_state`: `google_free_1/2` = `exhausted`, `next_allowed_at=00:05Z`, note `parked kind=spend est=utc_day_end`; `load_group_states()` сохраняет note/state.
3. `MemoryManager.initialize()` немедленно вызывает P2 `_embed(["probe"])`. Если `"probe"` не в embed-кэше: primary 503 x1 -> park -> одна проба `google_free_1` (первая spend-parked группа в pool order) -> live 200 -> `embed group probe recovered | group=google_free_1` -> `set_group_state(healthy, probe_ok)`; затем `fire_and_forget` backfill. Если `"probe"` в кэше - init не делает HTTP, но сразу после init запускается `backfill_archive_vectors`/`backfill_graph_fact_vectors`; первый cache-miss batch проходит тот же P2-путь.
4. Если init/backfill не сработали, первый `embed_recovery_tick` - не позже 600 s, `_embed_backfill_probe_last=0`, backlog > 0 (forensic 4 860 eligible без vec) -> bounded backfill P2. Probe-интервал 900 s **на группу**, не глобальный; второй P2 может probe-проверить google_free_2, если google_free_1 в 5xx.
5. Ожидаемые факты: один `embed transport error | alias=primary` (не серия 4 на операцию), один probe Google, `graph_facts_vec` растёт, semantic KNN hit, backlog уменьшается; `google_free_2` может остаться parked - одной здоровой ноги достаточно.
6. Если Google 429/5xx: группа остаётся parked, credential cooldown, повторов в операции нет; это честная деградация, не VERIFIED. `apinet` 503 остаётся внешним. Admission fallback-вектора - существующий MSI-гейт; smoke должен подтвердить фактическую запись (при отказе admission это отдельный дефект, не probe).
7. Если процесс **не** рестартован, N01: credential cooldown после 429 не даст probe до 00:05Z; этот путь не считается восстановлением.

## 7. Findings

### Blockers

Нет.

### Nonblocking

**EMBED-POSTDEPLOY-R1-N01 - probe не обходит credential cooldown (limitation, BACKLOG_ONLY).**
- Expected: bounded probe снимает spend/daily-park, когда провайдер снова отвечает 200.
- Actual: `_pick_group_probe()` требует `credential_health(alias) == healthy` (`:1697-1699`); `_on_error()` для 429 spend/daily ставит credential cooldown на тот же day-end delay (`:1912-1915`). Поэтому в **том же процессе** после 429 probe не выполняется до истечения cooldown/рестарта; тест `test_group_probe_spend_429_stays_parked_without_spam` это явно фиксирует. Post-deploy инцидент покрыт, т.к. рестарт очищает in-memory health; future in-process 429 - нет. Не блокирует этот corrective, но release note не должен заявлять универсальный self-heal spend-429 до 00:05Z.
- Evidence: source-read + указанный тест + независимый probe (healthy persisted state).
- Severity: low; Disposition: BACKLOG_ONLY; Repro: `pytest tests/test_p0_embed_503_failover.py::test_group_probe_spend_429_stays_parked_without_spam` + independent persisted-state probe; restart path verified separately.

**EMBED-POSTDEPLOY-R1-N02 - `_pick_group_probe` может пропустить второй healthy credential в той же группе (BACKLOG_ONLY).**
- Expected: probe берёт первый healthy credential spend-parked группы.
- Actual: `seen.add(group_id)` стоит **до** проверки `credential_health` (`:1686-1701`); если первый credential группы в cooldown/auth_failed, второй healthy credential этой группы не рассматривается. В подтверждённой prod-конфигурации одна нога на Google-группу (`google_free_1`, `google_free_2`), поэтому на текущий инцидент не влияет; для multi-key одной группы - backlog. Не блокирует.
- Evidence: source-read; отдельных runtime-тестов на multi-key группу нет.
- Severity: low; Disposition: BACKLOG_ONLY; Repro: source-read `_pick_group_probe` (`seen` before health); prod config has one key/group, so not exercised live.

## 8. Ограничения ревью

- Production smoke, реальный fallback->vector->KNN и backlog before/after не выполнялись (нет prod/SSH/LLM в этой полосе); это deploy-проверка DevOps.
- pin-guard и B1/B2/B3 не перезапускались: изменённая поверхность - только service/test, UI/routes/pins не менялись; builder evidence сохранён, release assembly обязан перепрогнать.
- Probe state (`_group_probe_last`) - per-process; forensic подтверждает один production-процесс; при нескольких процессах худший случай - одна проба на процесс за 900 s, без DDL/БД-координации.
- Probe только P2_REPAIR; P0/P1/P3 group cooldown уважают и probe не запускают.
- Probe throttle отмечается до HTTP; если scheduler занят, `_attempt_group_probe` возвращает None, и окно 900 s расходуется без HTTP - bounded, но возможна задержка восстановления.
- `apinet` 503 и Google 429 - внешние; candidate не делает apinet рабочим и не отменяет фактический spend.
- Reviewer не менял `progress_scope.json`, `workflow_state.md`, очередь, продукт, тесты или деплой; этот файл - единственная запись.
