# QRNG P5A F02 — IBM row state machine (Architect decision)

- **Роль/режим:** Architect, узкое architecture-decision по IBM-строке `task_jobs`; read-only по продукту/тестам. Артефакт — только этот файл в canonical master. Без SSH/prod/deploy/LLM, без правок продукта и тестов.
- **Дата:** 2026-11-24 12:20 +12:00.
- **Master base:** `ce5163fc8` (после r6 `227519545`); артефакт коммитится поверх, только этот файл.
- **Product worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/vmq-onto-01-3689dd92710d-b2ad4f66`, branch `fix/qrng-p5a-2026-11-24`, HEAD `db8aacfaa`, product `0504ba5ca`; worktree clean.
- **Reviewed:** `review-p5a-r6.md` (sha256 `26efa75d…`), Arbiter `arbiter-2026-11-24.md` (`44579f5d3`), evidence `p5a-2026-11-24.md` (worktree), map rows `QAN-REC-IBM-01/02/03` (PENDING), `arch-decision-2026-11-17.md` D7.
- **Предмет:** r6 `ARCHITECTURE_DECISION_REQUIRED`: живой pending/tag submit может быть закрыт recovery до `sampler.run`; positive-absent tag закрывается `submit_uncertain` мгновенно; live finish — отдельный путь.

## 0. Решение одной фразой

**Платная отправка IBM разрешена только после двух token-valid строгих checkpoint'ов (`pending/prepared` → `pending/submitting`), recovery действует только на строки без живого lease и сначала атомарно отзывает токен, `submitting`/legacy без job ID закрывается `submit_uncertain` только по достижении `job_max_age`, а все terminal-записи идут через одну идемпотентную settlement-функцию с exactly-once deposit по `batch_id = sha256(job_id)`.**

Схема/DDL не меняются; используются существующие `task_jobs.status/heartbeat_at/fencing_token/deadline_at/payload.cursor`, `TaskJobStore`, `JobHeartbeat`, `takeover`-семантика.

## 1. JSON decision

```json
{
  "artifact": "qrng-p5a-ibm-state-machine",
  "role": "Architect",
  "date": "2026-11-24",
  "mode": "read-only product/tests; artifact-only commit in canonical master; no SSH/prod/deploy/LLM",
  "base_master": "ce5163fc8",
  "reviewed_candidate": "db8aacfaa",
  "product": "0504ba5ca",
  "branch": "fix/qrng-p5a-2026-11-24",
  "arbiter": "44579f5d3",
  "review": "plans/features/vmq-onto-01/evidence/qrng-p5-ui/review-p5a-r6.md",
  "verdict": "APPROVED_ONE_BOUNDED_INCREMENT",
  "seam": "P5A-R1-F02#live-pending-single-owner + P5A-R1-F02#positive-absent-bounded-retry",
  "schema_change": false,
  "ddl": false,
  "migrations": false,
  "new_flags": false,
  "new_service_or_scheduler": false,
  "owner_invariant": "A paid IBM submit is allowed only after a token-valid strict pre-submit checkpoint; recovery may act only on a row without a live lease and must atomically revoke the token before any settlement; an unresolved row without a known job is never terminally settled before its submit bound; all terminal writes go through one idempotent token-checked settlement; deposit is exactly-once by deterministic batch_id.",
  "single_owner_basis": "task_jobs.status + heartbeat_at (existing lease) + fencing_token; no owner_id, no new registry",
  "single_owner_decision": "recovery only for non-live rows (status != running, or heartbeat_at NULL/stale); live claims are not registered in _ibm_recovering; _ibm_recovering remains a process-local duplicate-attach guard, not an ownership authority",
  "prepared_submitting_model": {
    "prepared": "cursor.state=pending + config_fp present + submit_started_at absent: the owner has claimed but has not attempted submit; no IBM job can exist; safe to abandon immediately after lease takeover",
    "submitting": "cursor.state=pending + submit_started_at present (+ job_tag): submit may have reached IBM; never settle before submit_bound; resolve by job ID or tag",
    "legacy_pending": "cursor.state=pending without submit_started_at/config_fp (written by pre-candidate code): treated as submitting (conservative), never abandoned immediately"
  },
  "bound": "submit_bound = max(row.deadline_at, cursor.submit_started_at + job_max_age, row.created_at + job_max_age); default job_max_age=3600s",
  "late_horizon": "max(2 * job_max_age, 86400s); after it an unresolved terminal row is closed late_window_expired and stops fencing slots",
  "settlement_function": "_settle_ibm_row(row, cursor, action=completed|failed|cancelled|quarantine, cursor_policy=terminal|keep, fencing_token=...); service callback _settle_ibm_job(job_id, ...) used by IbmQuantumRuntimeClient",
  "exactly_once_deposit": "existing batch_id = 'ibm_' + sha256(job_id)[:32] + INSERT OR IGNORE; repeated/concurrent deposit returns the same id",
  "config_isolation": "config_fp is present in claim/prepared and submit/submitting checkpoints; a non-live unresolved row with a different fp is quarantined; live rows are never quarantined mid-flight; deposit uses the fingerprint captured at refill/smoke start, never the current-at-deposit fingerprint",
  "one_increment": "product files only services/mca_random_source.py; tests only tests/test_qrng_p5_ibm_adapter.py; evidence this file; no sixth patch after the seam re-review",
  "rows": {
    "QAN-REC-IBM-01": "REVIEW after decision + one committed candidate with T1-T6 green + seam-only re-review without contract violation; VERIFIED only live",
    "QAN-REC-IBM-02": "same; VERIFIED only live read-only check + hardware smoke",
    "QAN-REC-IBM-03": "same; VERIFIED only live restart/transient/rotation/fallback"
  },
  "owner_gate": false,
  "blockers": [
    "live IBM credentials (API key + full CRN) and a real QPU are external and not available now",
    "qiskit-ibm-runtime==0.52.1 is not installed locally; production install/import is a live prerequisite",
    "no production deploy/SSH in this decision; VERIFIED requires a deployed candidate and live evidence",
    "before REVIEW the candidate evidence p5a-2026-11-24.md must exist in canonical master or be referenced by branch + commit"
  ]
}
```

## 2. Почему это не шестая заплатка

r6 воспроизвёл не «ещё один баг», а **отсутствие барьера между решением «отправить» и durable следом отправки**:

- `_run_durable` захватывает claim (2194–2217), `mark_running` ставит `heartbeat_at` (2219–2226), но живой claim не виден recovery как «живой»: `_ibm_recovering` (3686) — in-memory и заполняется только для recovery-задач (5856–5869).
- `_run_on_backend` пишет cursor `pending/job_tag` **до** `sampler.run` (2561–2567) и до появления job ID. Recovery сканирует `running` без lease (5766–5769), видит pending/tag, `find_job_by_tag` возвращает положительный «нет job» (2645), и `_settle_ibm_row(failed, submit_uncertain)` закрывает строку и освобождает слот (5817–5823) **до** реального submit.
- Дальше `sampler.run` всё равно отправляет платный job (2577), живой `_job` видит revoked claim и не делает deposit (2269–2277), batch = 0.
- Отдельно: положительный «нет job» — не доказательство отсутствия навсегда; нужен bounded retry до `job_max_age` (Arbiter step 1), а не мгновенный terminal.

Лечение — два барьера и одно правило:

1. **Pre-submit barrier:** без token-valid checkpoint `pending/submitting` нельзя вызывать `sampler.run`; checkpoint после sampler construction, непосредственно перед run.
2. **Lease barrier:** recovery не трогает живую строку; перед settlement отзывает токен атомарно, поэтому живой писатель после takeover не может ни submit-checkpoint, ни deposit.
3. **Bound:** пока job ID/tag не разрешён, строка не terminal до `submit_bound`; после — один явный `submit_uncertain`.

Это закрывает и r6-ветку (live pending), и немедленный `submit_uncertain`, и «positive absent» без окна. Дополнительно устраняется реальная liveness-дыра: `_ibm_active_jobs` считает активными строки без `since`, а recovery сканирует с `since` (5764–5769) — древняя unresolved-строка могла навсегда фенсить слот.

## 3. Durable state machine

Единица — строка `task_jobs` с `kind="random.ibm_job"`. Поля-источники: `status`, `heartbeat_at`, `fencing_token`, `deadline_at`, `created_at`, `payload.cursor`.

Обозначения:

- `stale = mca_gates.job_stale_seconds()` (env-only, default 60; `mca_gates.py:1351-1353`).
- `max_age = service._ibm_job_max_age()` (PG `random.ibm.job_max_age_seconds`, default 3600; `mca_gates`/`param_catalog`).
- `submit_bound = max(deadline_at, submit_started_at + max_age, created_at + max_age)` (максимум по непустым величинам; для реального claim `deadline_at` уже = claim + `max_age`, `mca_random_source.py:2205`).
- `late_horizon = max(2 * max_age, 86400)` (совпадает с текущим `since` сканера, 5764–5765).
- `live(row) = row.status == "running" and heartbeat_at is not NULL and heartbeat_at >= now - stale`.

| # | Durable state | Кто владелец | Кто пишет | Условие перехода |
|---|---|---|---|---|
| S0 | `queued`, cursor отсутствует (claim checkpoint пишется после `mark_running`) | нет | owner (`mark_running`), recovery | `mark_running` → S1; queued старше `stale` → recovery `abandoned_before_submit` (submit невозможен: run идёт только после S2) |
| S1 | `running` + `pending(prepared)`: `config_fp`, `claimed_at`, нет `submit_started_at` | owner (fresh heartbeat) | owner checkpoint; recovery после takeover | owner: sampler construction → strict submit checkpoint → S2; takeover → `interrupted` + token+1; recovery видит prepared → S8 |
| S1a | `running`/`interrupted`, cursor отсутствует (crash до S1 или legacy) | — | recovery | доказательства отсутствия submit нет: unresolved до `submit_bound`, затем S7 (`submit_uncertain`); немедленный release запрещён |
| S2 | `running` + `pending(submitting)`: `submit_started_at`, `job_tag`, `config_fp`, backend/shots/qubits | owner | owner checkpoint; recovery только после takeover | `sampler.run` вернул job ID → S3; `run` бросил `sent=true`/crash → остаётся S2; recovery при отсутствии job: tag query, при `now >= submit_bound` → S7 (`submit_uncertain`) |
| S3 | `running` + job: cursor `submitted/queued/running`, `job` | owner | owner poll checkpoint; recovery после takeover | IBM DONE + result → S4; IBM failed/cancelled → S6; age ≥ max_age → cursor `expired` (остаётся unresolved) |
| S4 | `running` + `completed` (job есть, batch нет) | owner | owner deposit + settlement; recovery attach/deposit | deposit exactly-once → S5; crash после checkpoint → recovery attach/deposit → S5 |
| S5 | `completed` + cursor `completed` (+ batch) | — | settlement | терминально; batch существует |
| S6 | `failed`/`cancelled` + cursor `failed`/`cancelled` | — | settlement | терминально (IBM terminal outcome); batch при наличии завершает completed |
| S7 | `failed` + reason `submit_uncertain` + cursor `failed` + `submit_uncertain=true` (job_tag сохранён) | — | settlement | терминально, слот свободен; tag re-probe в пределах `late_horizon`: job найден → S3/S4 (поздний paid result), иначе закрыто |
| S8 | `failed` + `abandoned_before_submit` + cursor `failed` + `abandoned=true` | — | settlement | терминально; submit не мог произойти |
| S9 | `failed` + cursor `quarantined=true` | — | settlement (quarantine) | терминально; старый config не смешивается |
| S10 | `interrupted` (watchdog/takeover) + unresolved cursor | — | recovery | tag/attach/deposit как S2–S4; terminal settlement |
| S11 | `failed` (watchdog `attempts_exhausted`) + unresolved cursor | — | recovery | как S10; max_attempts=1, поэтому watchdog не возвращает IBM-строку в `queued` |

Ключевые инварианты:

1. **Нет run без S2.** `sampler.run` вызывается только после успешного strict checkpoint S2. Если checkpoint вернул `False` (token mismatch/DB error) — abort, run не вызывается.
2. **S1 доказуемо без submit.** S1 создаётся до sampler construction; run только после S2. Поэтому S1 можно безопасно закрыть `abandoned_before_submit`.
3. **S2 не закрывается до bound.** Даже если lease истёк и recovery отозвал токен, S2 остаётся unresolved до `submit_bound`; resolution — job ID (checkpoint S3) или tag query. Это закрывает окно «takeover после S2, run ещё впереди»: tag уже durable, job будет найден.
4. **S2 не перезаписывается живым владельцем после takeover.** Takeover делает `status=interrupted` + `fencing_token+1`; все checkpoint/finish старого владельца отклоняются (TaskJobStore `save_checkpoint`/`finish`, 990–1037/672–737).
5. **Один terminal writer.** Никакой второй `finish`-путь не пишет terminal status/cursor IBM-строки.
6. **Поздний результат.** S3/S4 и S7 с job ID/tag разрешаются attach/poll; S7 без job ID — bounded tag re-probe в пределах `late_horizon`; после horizon — `late_window_expired`, чтобы строка не фенсила слот вечно.

## 4. Allowed writers

| Writer | Что может писать | Ограничение |
|---|---|---|
| Owner (`IbmQuantumRuntimeClient` в `_run_durable`/`_run_on_backend`) | S1 claim checkpoint, S2 submit checkpoint, S3 submitted/poll checkpoints, deposit | все записи с captured `fencing_token`; S1/S2 strict (False → abort); deposit — captured `config_fp` + deterministic `batch_id` |
| Owner settlement | terminal status+cursor через `settle` callback (`_settle_ibm_job`) | только с текущим токеном; после revocation callback вернёт `False`, live path не заявляет success |
| Recovery (`_recover_ibm_jobs`) | takeover S1/S2 (atomic interrupt + token+1), tag/late checkpoints, dispatch attach | только non-live rows; config quarantine только non-live; S2 не settlement до bound |
| Recovery (`_recover_ibm_job`) | attach/poll checkpoints, deposit, terminal settlement | `_ibm_recovery_guard` + token; deposit exactly-once; live guard |
| Generic watchdog (`mca_watchdog.sweep`/`takeover_stale`) | `running` stale → `interrupted` + reason + token+1 | не пишет IBM cursor и не выбирает IBM settlement; recovery подхватывает S10/S11 |
| Никто иной | — | запрещено писать `payload.cursor`/terminal status IBM-строки |

`_ibm_recovering` (3686, 5522–5525, 5856–5869, 5979) остаётся **process-local singleflight для attach-задач**. Он не является ownership authority и не должен заполняться живым claim: иначе тот же probe воспроизведётся в другом процессе/после рестарта. Два процесса recovery могут одновременно attach-иться к одной non-live строке; это допустимо: deposit exactly-once по job ID, terminal settlement идемпотентен и token-checked. Кросс-процессный реестр не нужен.

## 5. Settlement contract (одна точка)

`_settle_ibm_row(row, cursor, *, action, result_ref, reason_code, error_code, fencing_token, cursor_policy="terminal")` (`mca_random_source.py:5648-5720`) расширяется:

- `action ∈ {completed, failed, cancelled, quarantine}`; `quarantine` сам делает token+1 (5722–5739), остальные требуют token match, `not quarantined`, `config_fp` match (для terminal).
- `cursor_policy="terminal"` — писать terminal cursor (completed/failed/cancelled); `"keep"` — оставить cursor unresolved (локальный сбой live-владельца, IBM outcome неизвестен: recovery должен иметь возможность attach/poll).
- Идемпотентность: повторный вызов возвращает `True`, если row уже `completed`; повторный `failed/cancelled` с тем же токеном не создаёт второй исход.
- `finish` первым, cursor вторым (status — authority; cursor best-effort, как сейчас 5709–5719). Если cursor не записался, completed-строка не фенсит слот; failed/cancelled+unresolved будет повторно обработан recovery.
- Для `completed` precondition: реальный batch уже зачислен (deposit вернул `batch_id`) или `_ibm_batch_exists == exists` для recovery; smoke — исключение (не зачисляется).
- Live-путь больше не вызывает `job_store.finish` напрямую. `_finish_claim` (2228–2237) заменяется вызовом `settle` callback'а; callback передаётся из `RandomSourceService._fetch_batch`/`_run_ibm_smoke` в `IbmQuantumRuntimeClient.fetch`/`hardware_smoke`/`_run_durable`.
- `_settle_ibm_job(job_id, *, action, ..., cursor_policy="auto")` — тонкая обёртка сервиса: перечитывает row/cursor, для `auto` выбирает `keep`, если есть `job` или `submit_started_at`, иначе `terminal`; делегирует в `_settle_ibm_row`.

Deposit уже exactly-once: `batch_id = "ibm_" + sha256(job_id)[:32]`, `INSERT OR IGNORE` (5635–5646, 2892–2915); повторный/concurrent deposit возвращает тот же id. Это не меняется.

## 6. Точный минимальный implementation plan

Только `services/mca_random_source.py` и `tests/test_qrng_p5_ibm_adapter.py`; без `task_supervisor.py`, без схемы/DDL, без web/UI, без новых флагов.

### 6.1 Product

1. **Строгие checkpoint'ы в client.**
   - `IbmQuantumRuntimeClient.fetch`, `hardware_smoke`, `_run_durable`: добавить `settle: Callable | None`; в `_run_durable` требовать его при `job_store is not None`.
   - В `_run_durable` после `mark_running`/перед fence: strict `save_checkpoint` S1:
     `{state: "pending", config_fp: <captured from service, fallback computed>, claimed_at: now, purpose, job_tag: "qrng-p5-<claim_id>"}`.
     `False` → `IbmError("claim_revoked", stage="claim", sent=False)`; submit не выполняется.
   - В `_run_on_backend` (при наличии `checkpoint_job_id`): **перенести** sampler construction и установку `job_tags` до checkpoint'а; вычислить `cfg_fp` до checkpoint'а (captured `config_fp`, fallback computed); strict `save_checkpoint` S2 непосредственно перед `sampler.run`:
     `{state: "pending", config_fp: cfg_fp, submit_started_at: now, job_tag, purpose, backend, instance, shots, qubits}`.
     `False` → abort до run.
   - `sampler.run` → job ID → `submitted` checkpoint (`state=submitted`, `job`, `submitted_at`, `config_fp`, остальные поля) — best-effort, как сейчас; tag уже durable, поэтому recovery найдёт job.
   - `_run_durable` exception/cancel: вызвать `settle(...)`, `cursor_policy="auto"` (S1 → terminal abandoned; S2/S3 → keep); success: deposit → `settle(action=completed, cursor_policy="terminal")`; если `settle` вернул `False` — `IbmError("claim_revoked", stage="settle", sent=True)`, не заявлять success. В exception/cancel путь settle best-effort: ошибка settlement не маскирует исходную ошибку (лог + re-raise оригинала). При completed settlement передать `cursor_extra={"job": <ibm_job_id>}`, если cursor его ещё не содержит (submitted checkpoint был best-effort).
   - `_checkpoint` (2417–2433) оставить best-effort для poll; для S1/S2 использовать `save_checkpoint` напрямую и проверять bool.

2. **Lease/takeover в сервисе.**
   - `_ibm_row_live(row)`: `status == "running"` и `heartbeat_at` не NULL и `>= int(time.time()) - stale`; иначе orphan.
   - `_takeover_ibm_row(row)`: одна транзакция `UPDATE task_jobs SET status='interrupted', reason_code='worker_lost', fencing_token=fencing_token+1, updated_at=? WHERE job_id=? AND status='running' AND (heartbeat_at IS NULL OR heartbeat_at < ?)`; вернуть новую строку/токен или `None`, если гонку проиграл. Никакого глобального `takeover_stale` из IBM-recovery (он затронул бы чужие kind).
   - `_ibm_recovery_guard` (5872–5893) дополнить `live(row)` проверкой (defense-in-depth); token/config/quarantine остаются.

3. **`_recover_ibm_jobs` (5749–5870) — новая branch-логика.**
   - Сканировать `queued/running/interrupted/failed/expired/cancelled` **без `since`** для активных/неразрешённых; horizon применять только к terminal re-probe, а не к обнаружению. Это устраняет вечный fence древней строкой (`_ibm_active_jobs` уже без `since`, 5482–5507).
   - `queued`: если `now - created_at >= stale` → `abandoned_before_submit`; моложе — skip (окно между enqueue и mark_running).
   - `running` + `live` → skip полностью (никакой quarantine/tag/settlement).
   - `running` + не live → `_takeover_ibm_row`; если `None` — skip до следующего прохода; иначе продолжить с новым токеном.
   - `quarantined` → skip; `config_fp` непустой и != current → `_quarantine_ibm_row` (только non-live).
   - Нет job ID:
     * `state=pending` + `config_fp` + нет `submit_started_at` → `abandoned_before_submit` (S1), release.
     * `submit_uncertain=true` + `job_tag`: в пределах `late_horizon` — tag query; transient → skip; найден → checkpoint `submitted+job` и продолжить attach; не найден → skip (уже terminal); за horizon → `late_window_expired`.
     * `job_tag` есть (S2/legacy): tag query; transient → skip; найден → checkpoint S3 и продолжить attach; не найден и `now < submit_bound` → skip (слот держится); `now >= submit_bound` → `submit_uncertain` + cursor failed + `submit_uncertain=true` + сохранить `job_tag`/`config_fp`/`submit_started_at`.
     * `job_tag` нет, cursor `failed/cancelled` → уже terminal, skip; иначе `now >= submit_bound` → `submit_uncertain`, иначе skip.
   - Job ID есть: tri-state batch (5601–5622); unknown → skip; exists → `completed/recovered_pool`; absent → `completed` cursor без batch → attach/deposit; `submit_uncertain=true` + job → attach/deposit (не terminal, иначе оплаченный поздний job теряется); `failed/cancelled` cursor без `submit_uncertain` → terminal settlement; любой другой state с job (`submitted/queued/running/expired/pending`) → attach (5872–5979), `_ibm_recovering` guard.
   - Digest: `submit_bound` считать один раз на строку; transient tag/attach/result никогда не terminal (5966–5970).

4. **Удалить дубли политики.** `_finish_claim` не оставлять как второй terminal writer; `_settle_ibm_row`/`_settle_ibm_job` — единственная terminal-точка. `_ibm_recovering` не использовать как ownership.

### 6.2 Tests (`tests/test_qrng_p5_ibm_adapter.py`)

- Расширить `_insert_task_row` (198–213): `created_at`, `deadline_at`, `heartbeat_age`, `fencing_token`; для orphan-строк по умолчанию `heartbeat_age > stale` (иначе recovery их законно пропустит), для live-теста — `heartbeat_age=0` явно. Прямые `client.fetch`-тесты (669, 706, 810, 854) передают `settle=svc._settle_ibm_job` и `config_fp=svc._ibm_config_fingerprint()` (не литерал `"fp"`), иначе settlement законно отклонит config mismatch.
- Существующие ожидания `row["status"] == "running"` после recovery (например, 1067–1084, 1213–1246) обновить: orphan-running после takeover становится `interrupted` (unresolved), а не `running`; live-ветка с fresh heartbeat остаётся `running` и recovery её пропускает.
- **T1 transient + positive-absent:** tag/attach/result transient → row/cursor unresolved, slot held, `sampler.calls == 0`; положительный absent до bound → unresolved; после bound → ровно один `submit_uncertain`; поздний tag в пределах horizon → adopt, 1 batch, `sampler.calls == 0`.
- **T2 batch tri-state:** unknown → unresolved/0 batch/slot held; exists → completed без дубля; absent → deposit ровно 1 (сохранить существующий 1053–1094).
- **T3 live overlap:**
  * T3a: gated `sampler.run`, fresh heartbeat, concurrent `_recover_ibm_jobs` → recovery skip; release → 1 sampler, 1 batch, row `completed`, ни одного `submit_uncertain`.
  * T3b: тот же gate, но heartbeat состарен → takeover+token bump; live submit продолжается; recovery не закрывает S2 до bound; после release job находится по tag/job ID → 1 batch; row completed; 0 повторных sampler.
  * T3c: restart/crash в S2 (без live), tag положительно absent до bound → unresolved/slot held; после bound → `submit_uncertain`; повторный refill не делает sampler.
  * T3d: crash после deposit до settlement (batch уже есть) → recovery `completed`, 1 batch, 0 sampler.
- **T4 rotation:** recovery-ротация (существующий 1325–1396) + live-ротация в трёх точках (до S2, во время wait, между deposit и settlement): ни одного batch с new fp, нет mix, новый config даёт ровно 1 submit; live-строка не quarantine'ится до истечения lease.
- **T5 stale fence:** после takeover/quarantine stale checkpoint/finish отклоняется, cursor не resurrected (расширить существующий 1213–1246).
- **T6 liveness:** (a) `running`/`prepared` старше 24h со stale heartbeat всё равно сканируется и закрывается `abandoned_before_submit`, слот освобождается; (b) terminal unresolved старше `late_horizon` → `late_window_expired`, `_ibm_inflight_count` падает; (c) queued-claim старше `stale` → abandoned.
- Regression: полный `tests/test_qrng_p5_ibm_adapter.py`, затронутый QRNG/F8-контур (p1/p2/p3 + param + round1025), `py_compile`, `git diff --check` на одном коммите.

## 7. Compatibility, rollback, effective config, failure/retry, observability

- **Схема:** без изменений. Новые поля только в `payload.cursor`: `claimed_at`, `submit_started_at`, `submit_uncertain`, `submit_uncertain_at`, `abandoned`, `quarantined` (последние два уже используются). `task_jobs`/`mca_random_batches` не меняются.
- **Legacy-строки:** production IBM-строк нет (deploy 2.58.217/2.58.238: IBM `provider_unconfigured`, 0 jobs/batches); dev-строки `pending` без `submit_started_at`/`config_fp` трактуются как S2 (bounded), не abandoned. Строки с job ID идут существующим attach-путём. Миграция не нужна.
- **Rollback:** откат product-коммита не требует миграции; новые cursor-поля старый код игнорирует. Откат возвращает r6-баг, поэтому допустим только как аварийный до live; данные batch/claims не портятся.
- **Effective config:** поведение не за флагом и включается везде, где используется IBM-провайдер (key+CRN+package). `MCA_JOB_HEARTBEAT_SECONDS` (default 15), `MCA_JOB_STALE_SECONDS` (default 60), `random.ibm.job_max_age_seconds` (default 3600) — действующие границы; тесты обязаны прогонять factory defaults и явные малые значения, а не «выключенный флаг». Пользовательские настройки не сбрасываются.
- **Failure/retry:** transient (tag/attach/result/DB read) никогда не terminal; повтор на следующем refill/startup; bounded `submit_bound`; terminal `submit_uncertain` один раз; после `late_horizon` — `late_window_expired`; второй paid submit запрещён, пока слот/строка unresolved. `max_inflight=1` и daily caps сохраняются.
- **Observability:** `_ibm_jobs_snapshot` (5582–5599) уже отдаёт status/cursor state/job/backend/attempt/error/time; reason codes: `abandoned_before_submit`, `submit_uncertain`, `late_window_expired`, `config_changed`, `recovered`, `recovered_pool`, `task_failed`. Evidence принимает SQL/probe по `task_jobs` (status, reason_code, cursor, heartbeat_at, fencing_token), не скриншот.

## 8. Acceptance / exit condition / rows

**Exit:** один закоммиченный кандидат поверх `db8aacfaa` (без переписывания истории), T1–T6 зелёные, regression P5 + затронутый QRNG/F8 зелёный, `py_compile`/`git diff --check` rc 0. Reviewer ре-ревьюит **только F02-шов** и матрицу T1–T6; если нет контрактного нарушения — `QAN-REC-IBM-01/02/03` можно ставить **REVIEW**. Шестой локальный патч не открывается: новая ветка того же шва → Orchestrator/Architect, не Builder.

**VERIFIED только live** (не отменяется): установка/import `qiskit-ibm-runtime==0.52.1`; key/CRN/instance/region/backends/queue/usage read-only (0 job); bounded hardware smoke (реальные bits, job ID/backend/time/shots/usage, `deposited=false`); live refill → durable batch → reserve/draw; restart mid-job → attach/poll без resubmit; transient result/attach/tag без второго paid job; live overlap (gated submit + concurrent refill/startup) → 1 sampler/1 batch/1 terminal; rotation без mix; fallback IBM→ANU; `max_inflight=1` для concurrent refill/smoke. Fake/симуляция VERIFIED не даёт.

**Human Gate:** нет. Live credentials/QPU — внешний ввод и работа агентов, не вопрос владельцу; owner QA не назначается.

## 9. Что не входит

- UI-07/P5B, web/UI, status DTO — отдельные строки.
- `P5A-R4-N01` (smoke не вызывает recovery/quarantine старой config row) — backlog, не F02.
- F8 provenance 472/477/924, evidence 23/395 vs 50/308, PRNG-trap strength — backlog/doc, не блокеры.
- ANU/LfDR-путь, `RandomStore`, `TaskSupervisor`-контракт, `mca_random_*` схема — не меняются.
- Новый сервис/планировщик/poller/таблица/DDL/флаг — запрещены.

## 10. Честные границы

- Architect не запускал тесты и не менял продукт; это решение, не доказательство. Все T1–T6 должен выполнить Builder на одном коммите; Reviewer проверяет реализацию и самостоятельно воспроизводит риск-кейсы.
- `find_job_by_tag` зависит от того, что IBM реально сохраняет `job_tags`; текущий код терпит неудачу установки tags (2570–2576). Если реальный backend не сохраняет tag, S2 без job ID разрешается только по bound → `submit_uncertain`; это остаётся residual risk live-проверки, не скрывается.
- `job_max_age`/`late_horizon` — явные границы; поздний результат после `late_horizon` не опрашивается (строка закрывается, слот освобождается). Это осознанный bound против вечного fence, а не заявление, что IBM job не существует.
- Generic watchdog может отозвать lease раньше IBM-recovery; state machine это допускает (S10/S11), но именно поэтому S2 никогда не закрывается мгновенно.
- Production/deploy/SSH/LLM не выполнялись; deployed SHA/effective config не проверялись.

## 11. Итог для Orchestrator (кратко)

- **Owner invariant:** живой lease (status+heartbeat) + fencing_token; recovery — только non-live и только после атомарного token+1; `sampler.run` только после strict S2; S1 prepared закрывается сразу, S2/legacy/no-cursor — не terminal до `submit_bound`; одна `_settle_ibm_row`/`_settle_ibm_job`; deposit exactly-once по job ID.
- **Минимальные изменения:** `services/mca_random_source.py` (strict S1/S2, lease/takeover, recovery branch, settlement callback, late/liveness bounds), `tests/test_qrng_p5_ibm_adapter.py` (T1–T6 + helper). Без схемы/DDL/флагов/сервиса/web.
- **Проверки:** T1 transient/positive-absent, T2 tri-state, T3 live overlap/restart, T4 rotation, T5 stale fence, T6 liveness; regression P5 + QRNG/F8 + py_compile/diff-check на одном коммите.
- **REVIEW:** после одного закоммиченного кандидата и seam-only ре-ревью без контрактного нарушения — `QAN-REC-IBM-01/02/03` → REVIEW; VERIFIED только live; owner gate нет.
