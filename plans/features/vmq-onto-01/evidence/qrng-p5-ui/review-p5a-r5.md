# QRNG P5A r5 - независимое ревью terminal-cursor fix

- Reviewer: independent subagent; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24 11:40 +12:00.
- Режим: read-only product/tests; artifact - только этот файл в canonical planning master. Без SSH/prod/deploy/release/LLM. Живых IBM credentials/QPU не было.
- Reviewed r4 base: b8314bde1a400468621b079f4a6808226a5ecff3. Tip: 953242e8c1d829223162bf49f6511984a6e1fc80. Product: eb49aa318. Branch fix/qrng-p5a-2026-11-24, remote совпадает, worktree clean.
- Previous: 07230c311 NEEDS_FIXES (terminal cursor skip; atomic claim/quarantine submitted confirmed).
- Source: owner input 2026-11-24-qrng-ibm-p5-ui-correction.md; map QAN-REC-IBM-01/02/03; evidence p5a-2026-11-24.md (r5).

## JSON verdict

{
  "review": "QRNG P5A r5 - terminal IBM cursor recovery",
  "verdict": "NEEDS_FIXES",
  "verdict_scope": "Implementation candidate only. Terminal cursor completed/failed/cancelled happy paths are reconciled; atomic claim and submitted-cursor quarantine preserved. Two F02 isolation/failure paths remain: transient recovery errors release the slot and lose a DONE result; a recovery task in flight during config rotation can deposit the old job under the new config. No live QPU/account proof.",
  "base": "b8314bde1a400468621b079f4a6808226a5ecff3",
  "tip": "953242e8c1d829223162bf49f6511984a6e1fc80",
  "candidate_product": "eb49aa318",
  "branch": "fix/qrng-p5a-2026-11-24",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "resolved": ["P5A-R1-F01", "P5A-R1-F03-core", "P5A-R1-F04", "P5A-R2-N01"],
  "partially_resolved": ["P5A-R1-F02", "P5A-R3-F01"],
  "recommended_row_status": {
    "QAN-REC-IBM-01": "PENDING",
    "QAN-REC-IBM-02": "PENDING",
    "QAN-REC-IBM-03": "PENDING"
  },
  "blockers": [
    {
      "id": "P5A-R1-F02",
      "severity": "P1",
      "class": "IN_SCOPE",
      "status": "OPEN",
      "title": "Transient recovery error после DONE трактуется как terminal failed: cursor failed, slot release, старый paid result потерян, новый job допустим",
      "source_refs": [
        "requirements-map-qrng-recovery-2026-11-17.json QAN-REC-IBM-03: поздний результат в durable-пул; unknown status через IBM; без второго платного job",
        "intake-2026-11-24.md §4: late result; no duplicate paid jobs"
      ],
      "expected": "Retryable/transient result/attach/network/timeout ошибки recovery оставляют job unresolved (slot/fence), повторяют attach/result; terminal failed/cancelled (или доказанно невалидный result) закрывают строку. DONE job с ошибкой чтения результата не должен приводить к новому paid submit.",
      "actual": "_recover_ibm_job (5833-5849) для любого IbmError, кроме job_state cancelled/expired, ставит row failed и cursor failed. _wait_job result-ошибка имеет job_state=completed, но код всё равно ставит failed; cursor completed теряется, _ibm_row_unresolved становится false, слот освобождается. Generic exception (5851-5856) также ставит failed. Retryable/unknown/tag lookup errors не различаются.",
      "repro": "Temp probe: row running cursor job=ERR1 state=completed; FakeJob.status()=DONE, result() raises RuntimeError('temporary result read failure'). _recover_ibm_jobs -> row status=failed reason=provider_unavailable, batches=0. Следующий refill_if_needed(force=True) -> provider=ibm_quantum completed, sampler_calls=1, batches=1. Старый DONE result потерян, создан новый paid job.",
      "disposition": "Блокер IBM-03. Различать terminal job_state failed/cancelled и transient/retryable/unknown/result/attach/timeout: для transient не вызывать _finish_ibm_row/_set cursor failed, не освобождать slot, оставить row unresolved и повторить recovery (или park); terminal release только по доказанному IBM failed/cancelled/validation. Добавить тесты result timeout/network error, attach unknown, tag lookup error: no new sampler until resolved; retry succeeds once."
    },
    {
      "id": "P5A-R3-F01",
      "severity": "P1",
      "class": "IN_SCOPE",
      "status": "OPEN",
      "title": "Recovery task in flight during config rotation deposits old job under new config and overwrites quarantine",
      "source_refs": [
        "QAN-REC-IBM-03: old config late result не смешивается с новым key/CRN",
        "P5A-R3-F01: config quarantine/fencing token"
      ],
      "expected": "Recovery task фиксирует claim row/config/token и перед deposit/finish повторно проверяет, что row всё ещё running/interrupted и config_fp/fencing_token не изменены. После quarantine старый result не зачисляется и не перезаписывает terminal строку.",
      "actual": "_quarantine_ibm_row инкрементирует fencing_token и закрывает row failed/quarantined, но уже запущенный _recover_ibm_job не проверяет token/status после resume. _recover_ibm_job успешно вызывает _ibm_deposit_batch (current fingerprint) и _finish_ibm_row completed без fencing_token, поэтому может перезаписать quarantined row и зачислить старый job под новым config. _run_durable token check есть, recovery path - нет.",
      "repro": "Temp probe: row running cursor job=ROT1 config_fp=old; _recover_ibm_jobs starts recovery; during FakeJob.result sleep меняется key на new, второй _recover_ibm_jobs quarantine-ит row (started=0); старый recovery завершается: row status=completed reason=recovered, batch config_fingerprint=new_fp, external_ref job=ROT1. Old result смешан с новым config, quarantine overwritten.",
      "disposition": "Блокер credential-rotation/IBM-03. В _recover_ibm_job сохранить token/config_fp на старте и перед resume/deposit/finish перечитывать row: если status не running/interrupted, token изменился, cursor quarantined или config_fp != current - abort без deposit/finish. Добавить тест rotation во время recovery: старый batch не создаётся/не списывается, row quarantined, новый job проходит."
    }
  ],
  "nonblocking": [
    {
      "id": "P5A-R5-N01",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "_ibm_batch_exists DB read error возвращает False и может привести к duplicate batch",
      "repro": "5578-5594: любой Exception -> logger.warning + return False; _recover_ibm_jobs затем считает batch отсутствующим и запускает resume/deposit. При transient DB read error существующий batch не распознан.",
      "expected": "Ошибка lookup отличается от отсутствия batch; recovery не депозитит при неизвестном результате.",
      "actual": "Возможен duplicate batch по тому же job ID при сбое чтения; не второй paid job, но дубль пула.",
      "disposition": "Nonblocking data-edge; вернуть error/keep unresolved, не False."
    },
    {
      "id": "P5A-R4-N01",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "Smoke path не вызывает recovery для старой config row с running claim",
      "repro": "_run_ibm_smoke/_ibm_skip_reason видит active rows только через _ibm_active_jobs, который отфильтровывает cursor.config_fp != current; старый running claim slot active.0 не quarantine при smoke; claim slot занят, smoke получает job_in_progress. Refill_if_needed вызывает recovery и quarantine, smoke - нет.",
      "expected": "Перед smoke также quarantine-ить старые config rows или вызывать recovery.",
      "actual": "Новый key/CRN может сделать refill, но первый smoke до refill/startup блокируется занятым слотом; не paid job, credential-rotation UX.",
      "disposition": "Добавить recovery kick в smoke path."
    },
    {
      "id": "P5A-R1-N01",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "F8 provenance note Settings 472->924",
      "repro": "tests/fixtures/round1025/f8_baseline.json / catalog_baseline.json; фактически Settings 477; F8 counts 659/121/119/23/delta 258 верны.",
      "expected": "Settings 472->477.",
      "actual": "924 не выводится из кода; doc-only.",
      "disposition": "Doc reissue."
    },
    {
      "id": "P5A-R1-N02",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "Evidence r5 всё ещё содержит старые 23/395 наряду с 42/299",
      "repro": "p5a-2026-11-24.md §2: 42/299; RED/GREEN: 23/23, 395/395.",
      "expected": "Одно актуальное число.",
      "actual": "Doc-only inconsistency.",
      "disposition": "Doc fix."
    },
    {
      "id": "P5A-R1-N03",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "instance/region/channel остаются SECRET_VALUE из-за категории keys",
      "repro": "param_catalog IBM-поля; settings_view protected -> value_exposed=False. UI-07 constraint.",
      "expected": "Владелец видит instance/region/channel; key/CRN маска.",
      "actual": "Backend P5A не ломается; UI-07 должен читать defaults/check DTO.",
      "disposition": "UI-07/backlog."
    },
    {
      "id": "P5A-R1-N04",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "PRNG-trap test слабый",
      "repro": "monkeypatch random.Random; IBM-тракт не использует random/secrets/numpy.",
      "expected": "Трап на добавление PRNG в extraction.",
      "actual": "Тест проходит без реального запрета.",
      "disposition": "Усилить при следующем касании."
    }
  ],
  "not_verified": [
    "Нет живых IBM credentials/QPU: read-only check, smoke, реальные bits, usage/RU, refill->pool->draw, restart/no-resubmit, late result, fallback IBM->ANU не проверены.",
    "qiskit-ibm-runtime==0.52.1 не установлен локально; production import/install не проверены.",
    "Production/deploy/SSH не выполнялись; deployed SHA/effective config не проверялись.",
    "UI-06/UI-07 не входят в P5A; web/UI не менялись; visual gate неприменим.",
    "42 P5 passed; 212 F8/param/p1/p2/p3 passed; 29 F8 passed; 299 broad не перезапускался полностью (1 env-only subprocess DuplicateHandle). Pre-existing test_ia_inventory::test_no_orphan_tabs падает на base/tip (нет var MODULES = в web/app.js).",
    "Atomic claim uses existing SQLite task_jobs unique partial index idx_task_jobs_coalesce_active; no DDL in diff; task_jobs has no PG table."
  ],
  "scope": {
    "product_files": ["services/mca_random_source.py"],
    "test_files": ["tests/test_qrng_p5_ibm_adapter.py"],
    "evidence_files": ["plans/features/vmq-onto-01/evidence/qrng-p5-ui/p5a-2026-11-24.md"],
    "no_ddl_migrations": true,
    "no_web_ui_changes": true,
    "no_new_qrng_service_scheduler_reserve": true,
    "unified_reply_untouched": true
  },
  "commands": [
    {"cmd": "git rev-parse HEAD / origin / status", "result": "953242e8c == origin/fix/qrng-p5a-2026-11-24; clean"},
    {"cmd": "py -3 -m pytest tests/test_qrng_p5_ibm_adapter.py -q", "result": "42 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py tests/test_param_catalog.py tests/test_qrng_p1_isolation.py tests/test_qrng_p2_lfdr.py tests/test_qrng_p3_selector.py -q", "result": "212 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py -q", "result": "29 passed"},
    {"cmd": "py_compile changed files", "result": "rc 0"},
    {"cmd": "git diff --check b8314bde1..953242e8c", "result": "rc 0"},
    {"cmd": "gen_param_registry_round1025.py --check", "result": "CHECK OK 659"},
    {"cmd": "temp probe result error after DONE", "result": "row failed/provider_unavailable, batches=0; next refill IBM completed sampler=1 batches=1 (old DONE lost)"},
    {"cmd": "temp probe rotation during recovery", "result": "row completed/recovered; batch config_fingerprint=new_fp; old ROT1 result under new config, quarantine overwritten"},
    {"cmd": "atomic claim/config tests", "result": "test_atomic_claim_two_fetches_one_sampler, test_concurrent_refill_and_smoke_one_sampler, test_config_rotation_quarantines_old_allows_new passed in 42"}
  ],
  "live_blockers": [
    "Owner: API key + full CRN через защищённые поля; не писать в evidence.",
    "Production venv/образ: qiskit-ibm-runtime==0.52.1 install + import/version/latency; без пакета dependency_missing.",
    "Read-only live check: key/CRN/instance/region/backends/queue/usage/RU, ноль job, paid-job count неизменен.",
    "Bounded hardware smoke: реальные bits, job ID/backend/time/shots/usage, deposited=false.",
    "Live refill -> durable IBM batch -> reserve/draw; ANU/LfDR не перезаписаны; provenance/usage.",
    "Restart mid-job: attach/poll no resubmit; late DONE once; transient result/attach error не теряет job и не создаёт второй paid submit; rotation during recovery не смешивает old/new config.",
    "Concurrent refill/smoke max_inflight=1; config rotation old row quarantined; fallback IBM->ANU; no hidden PRNG.",
    "UI-07: real IBM card/check/smoke/usage/jobs/mobile; UI-06 approved separately."
  ],
  "rfl": [
    "RFL-P5A5-1: terminal cursor completed/failed/cancelled happy paths fixed; atomic claim/quarantine submitted preserved; no DDL.",
    "RFL-P5A5-2: F02 remains open: transient result/attach/network errors release slot and lose DONE result; tag query/DB lookup errors can conflate unknown with absent.",
    "RFL-P5A5-3: config quarantine race remains: recovery task does not recheck status/token/config before deposit/finish and can overwrite quarantine under new config.",
    "RFL-P5A5-4: F01/F03 core/F04/N01 closed; no live proof.",
    "RFL-P5A5-5: pre-existing IA test failure base-bound; not attributable."
  ],
  "next_action": "Fix transient recovery classification and config/token recheck in _recover_ibm_job; add tests result timeout/network, attach unknown, tag lookup error, rotation during recovery. Then re-review only F02 seam. IBM rows remain PENDING; REVIEW after fix; VERIFIED only after live evidence."
}
## 1. Что закрыто

- Terminal cursor happy paths: `_recover_ibm_jobs` теперь quarantine old config before cursor; batch exists -> complete/release; completed без batch -> attach/deposit; failed/cancelled -> terminal/release; no job/tag -> submit_uncertain+failed+cursor failed; smoke completed -> release. 42 tests include running/cursor completed, failed/cursor completed, batch-exists, old config terminal, repeat recovery no duplicate, slot release and next refill. Atomic claim/concurrent/config tests still pass.
- Atomic claim: existing unique partial index `idx_task_jobs_coalesce_active` + existing `TaskJobStore.enqueue(job_id)`; no DDL. Concurrent fetch/refill+smoke one sampler; config rotation old submitted -> quarantined/new completed.
- N01 merge; F01/F03/F04 no regressions.

## 2. F02 remains open

- Transient result error after DONE: `_recover_ibm_job` catches any IbmError except cancelled/expired as failed; `_wait_job` result error has job_state=completed but code sets cursor failed. Probe: row failed/provider_unavailable, batches 0; next refill submits new IBM job, batches 1; old paid DONE result lost. Generic result/attach/tag lookup errors same class.
- Config rotation race: recovery task already running does not re-read row/token/config before deposit/finish; `_quarantine` bumps fencing_token and sets row failed/quarantined, but `_recover_ibm_job` still deposits with current fingerprint and `_finish_ibm_row completed`. Probe: old ROT1 result stored with new config_fingerprint, row completed, quarantine overwritten. _run_durable checks token; recovery path does not.
- Both are in the original F02 acceptance (late result, no second paid job, config isolation) and need repair.

## 3. Tests/commands

- 42 P5 passed; 212 F8/param/p1/p2/p3 passed; 29 F8; py_compile/diff rc 0; F8 659/121/119/23, delta 258, Settings 477.
- 299 broad не перезапускался полностью; evidence says one env-only subprocess DuplicateHandle. Pre-existing test_ia_inventory::test_no_orphan_tabs падает на base/tip (нет var MODULES =); не регрессия.
- Visual gate не применялся: web/UI в diff нет. Temp probes вне repo; удалены.

## 4. Rows / live

- QAN-REC-IBM-01/02/03 остаются PENDING. Terminal happy paths fixed, atomic claim/quarantine submitted fixed, but transient recovery and rotation-during-recovery block IBM-03/shared lifecycle; IBM-01/02 близки.
- Live remaining: qiskit-ibm-runtime==0.52.1 install/import; owner key/CRN; read-only check (ноль job, usage/RU); bounded smoke real bits; refill->pool->draw; restart/no-resubmit; DONE result transient retry no second paid job; rotation during recovery no mix; concurrent refill/smoke max_inflight=1; fallback IBM->ANU; UI-07. VERIFIED только после live; никакого VERIFIED по fake/симуляции.

## 5. Итог

Terminal cursor happy paths and atomic claim/quarantine submitted are closed; F02 still open due transient recovery errors releasing a DONE job and recovery/config rotation race. Verdict NEEDS_FIXES; after transient classification/token recheck and tests, IBM-01/02/03 can move to REVIEW, then live/VERIFIED.
