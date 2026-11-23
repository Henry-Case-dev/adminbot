# QRNG P5A r4 - независимое ревью atomic claim/quarantine

- Reviewer: independent subagent; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24 11:25 +12:00.
- Режим: read-only product/tests; artifact - только этот файл в canonical planning master. Без SSH/prod/deploy/release/LLM. Живых IBM credentials/QPU не было.
- Reviewed r3 base: c679d80605d2b06fe0ad738c0fb22191a2d7b61f. Tip: b8314bde1a400468621b079f4a6808226a5ecff3. Product: e0d68db68. Branch fix/qrng-p5a-2026-11-24, remote совпадает, worktree clean.
- Previous: b8ef3ceec NEEDS_FIXES (F02 advisory fence; P5A-R3-F01 old config fence). F01/F03/F04/N01 closed.
- Source: owner input 2026-11-24-qrng-ibm-p5-ui-correction.md; map QAN-REC-IBM-01/02/03; evidence p5a-2026-11-24.md (r4).

## JSON verdict

{
  "review": "QRNG P5A r4 - atomic paid-slot claim and config quarantine",
  "verdict": "NEEDS_FIXES",
  "verdict_scope": "Implementation candidate only. Atomic paid-slot claim is real and uses the existing SQLite unique partial index; config quarantine works for cursor=submitted. A new terminal-cursor skip in recovery breaks crash/late recovery and can fence the claim slot. No live QPU/account proof, no deploy/release.",
  "base": "c679d80605d2b06fe0ad738c0fb22191a2d7b61f",
  "tip": "b8314bde1a400468621b079f4a6808226a5ecff3",
  "candidate_product": "e0d68db68",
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
      "title": "Recovery пропускает terminal cursor states до reconcile: running/failed claim row с completed cursor не завершается/не зачисляется; late result lost, claim slot fenced",
      "source_refs": [
        "requirements-map-qrng-recovery-2026-11-17.json QAN-REC-IBM-03: после рестарта незавершённый job восстанавливается, поздний результат в durable-пул",
        "intake-2026-11-24.md §4: late result в пул; no duplicate paid jobs"
      ],
      "expected": "Recovery сначала сверяет terminal cursor с durable row/batch: если строка running/interrupted/failed/expired, cursor completed/failed/cancelled не является достаточным основанием пропустить reconcile; валидный completed job зачисляется один раз, failed/cancelled закрывается, claim slot освобождается.",
      "actual": "_recover_ibm_jobs (5668-5698) пропускает cursor.state in (completed, failed, cancelled) до _ibm_batch_exists и до config quarantine. Строка running с cursor completed (сбой после checkpoint completed в _wait_job, до deposit/_finish_claim) не восстанавливается; row остаётся running, _ibm_active_jobs/_ibm_inflight_count держат job_in_progress, slot не освобождается. Строка failed с cursor completed не восстанавливается и batch не зачисляется. Старая config row с terminal cursor тем более не quarantine; при claim slot active.0 новый key/CRN получает job_in_progress.",
      "repro": "Temp probe: row status=running, cursor job=LATE1 state=completed, no batch; _recover_ibm_jobs() -> started=0, rows still running, batches=0, _ibm_skip_reason=job_in_progress, sampler_calls=0. Same row status=failed -> started=0, batches=0; поздний DONE не зачислен. Это окно возникает после checkpoint completed в _wait_job (2275) и до deposit/finish; процесса crash/ошибки достаточно.",
      "disposition": "Блокер IBM-03. Не пропускать terminal cursor без reconcile: если row status running/interrupted/failed/expired и batch отсутствует/не сверен, выполнить attach/result/deposit или terminal finish; cursor skip только для terminal row + существующего batch/reconciled. Добавить тесты: running+completed cursor, failed+completed cursor, old-config running+completed cursor (quarantine + slot release)."
    }
  ],
  "nonblocking": [
    {
      "id": "P5A-R4-N01",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "Smoke path не вызывает recovery для старой config row с running claim",
      "repro": "_run_ibm_smoke/_ibm_skip_reason видит active rows только через _ibm_active_jobs, который отфильтровывает cursor.config_fp != current; старый running claim slot active.0 не quarantine при smoke; claim slot занят, smoke получает job_in_progress. Refill_if_needed вызывает recovery и quarantine, smoke - нет.",
      "expected": "Перед smoke также quarantine-ить старые config rows или вызывать recovery.",
      "actual": "Новый key/CRN может сделать refill, но первый smoke до refill/startup блокируется занятым слотом; не paid job, но credential-rotation UX.",
      "disposition": "Не блокер отдельно, если recovery вызывается из refill/startup; добавить recovery kick в smoke path."
    },
    {
      "id": "P5A-R1-N01",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "F8 provenance note Settings 472->924",
      "repro": "tests/fixtures/round1025/f8_baseline.json / catalog_baseline.json; фактически Settings 477. F8 counts 659/121/119/23/delta 258 верны.",
      "expected": "Settings 472->477.",
      "actual": "924 не выводится из кода; doc-only.",
      "disposition": "Doc reissue."
    },
    {
      "id": "P5A-R1-N02",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "Evidence r4 всё ещё содержит старые 23/395 наряду с 39/295",
      "repro": "p5a-2026-11-24.md §2: 39/295; RED/GREEN: 23/23, 395/395. Фактически 39 tests.",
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
    "39 P5 passed; 212 F8/param/p1/p2/p3 passed; 29 F8 passed; 295 broad не перезапускался полностью (1 env-only subprocess DuplicateHandle). Pre-existing test_ia_inventory::test_no_orphan_tabs падает на base/tip (нет var MODULES = в web/app.js).",
    "Atomic claim uses existing SQLite task_jobs unique partial index idx_task_jobs_coalesce_active; no DDL in diff. task_jobs has no PG table; SQLite path verified."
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
    {"cmd": "git rev-parse HEAD / origin / status", "result": "b8314bde1 == origin/fix/qrng-p5a-2026-11-24; clean"},
    {"cmd": "py -3 -m pytest tests/test_qrng_p5_ibm_adapter.py -q", "result": "39 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py tests/test_param_catalog.py tests/test_qrng_p1_isolation.py tests/test_qrng_p2_lfdr.py tests/test_qrng_p3_selector.py -q", "result": "212 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py -q", "result": "29 passed"},
    {"cmd": "py_compile changed files", "result": "rc 0"},
    {"cmd": "git diff --check c679d8060..b8314bde1", "result": "rc 0"},
    {"cmd": "gen_param_registry_round1025.py --check", "result": "CHECK OK 659"},
    {"cmd": "schema inspect", "result": "unique partial idx_task_jobs_coalesce_active on coalesce_key WHERE status IN queued,running; TaskJobStore.enqueue has job_id; no DDL diff"},
    {"cmd": "temp probe terminal cursor completed", "result": "running row: recover_started=0, row running, batches=0, skip_reason=job_in_progress, sampler=0; failed row: recover_started=0, batches=0"},
    {"cmd": "tests atomic claim/concurrent/config", "result": "test_atomic_claim_two_fetches_one_sampler, test_concurrent_refill_and_smoke_one_sampler, test_config_rotation_quarantines_old_allows_new passed in 39"}
  ],
  "live_blockers": [
    "Owner: API key + full CRN через защищённые поля; не писать в evidence.",
    "Production venv/образ: qiskit-ibm-runtime==0.52.1 install + import/version/latency; без пакета dependency_missing.",
    "Read-only live check: key/CRN/instance/region/backends/queue/usage/RU, ноль job, paid-job count неизменен.",
    "Bounded hardware smoke: реальные bits, job ID/backend/time/shots/usage, deposited=false.",
    "Live refill -> durable IBM batch -> reserve/draw; ANU/LfDR не перезаписаны; provenance/usage.",
    "Restart mid-job: attach/poll no resubmit; late DONE once; crash after completed cursor before deposit -> recover once; config rotation old row quarantined; max_inflight=1 under concurrent refill/smoke.",
    "Fallback IBM->ANU quota/no-QPU/limit; no hidden PRNG.",
    "UI-07: real IBM card/check/smoke/usage/jobs/mobile; UI-06 approved separately."
  ],
  "rfl": [
    "RFL-P5A4-1: atomic claim is real: existing unique partial index + TaskJobStore.enqueue(job_id) claim; 39 tests include two fetches/refill+smoke/config rotation; no DDL.",
    "RFL-P5A4-2: config quarantine works for cursor=submitted; terminal cursor skip prevents reconcile of running/failed rows with completed cursor and blocks slot release.",
    "RFL-P5A4-3: F01/F03 core/F04/N01 closed; no live proof.",
    "RFL-P5A4-4: no live account/QPU/package; no VERIFIED on fake; pre-existing IA test failure not attributable."
  ],
  "next_action": "Fix terminal-cursor reconciliation in _recover_ibm_jobs (only skip terminal cursor for terminal rows with reconciled batch; otherwise attach/deposit or terminal finish), add running+completed and old-config+completed tests, and re-review the F02 seam. IBM rows remain PENDING; REVIEW after fix; VERIFIED only after live evidence."
}
## 1. Atomic claim - проверен

- Existing `task_jobs` has `job_id` parameter in `TaskJobStore.enqueue` (not new) and unique partial index `idx_task_jobs_coalesce_active` on `coalesce_key` for status IN queued/running (services/database.py:228-233). Diff c679..b831 does not change schema; no DDL.
- `_run_durable` claims slot `random.ibm.active.<slot>` with own uuid before fence; second claim gets existing active job_id, no sampler. 39 tests include two concurrent fetches (one sampler, one completed row, second job_in_progress), concurrent refill+smoke (one sampler), config rotation (OLDJOB quarantined, NEWJOB completed). Worktree test passes. SQLite path verified; task_jobs has no PG table.

## 2. Terminal cursor regression - блокер

- `_recover_ibm_jobs` now skips cursor.state completed/failed/cancelled at 5694-5698 before batch/config reconciliation. A claim row running with cursor completed is left running; no deposit, no finish; `_ibm_active_jobs`/`_ibm_inflight_count` keeps job_in_progress. Probe: recover_started=0, row running, batches=0, skip_reason=job_in_progress, sampler=0.
- Same for failed row with completed cursor: recover_started=0, batches=0; поздний DONE не зачислен. This window exists after `_wait_job` checkpoints state completed (2275) but before deposit/_finish_claim; process crash or error is enough.
- It also undermines config quarantine: old-config running row with terminal cursor is skipped before `_quarantine_ibm_row`; active slot `random.ibm.active.0` remains occupied; new key/CRN can get job_in_progress. The r3 quarantine test uses cursor submitted, not terminal.

## 3. N01/F01/F03/F04

- N01 merge `_note_ibm_success` preserves full usage; test asserts usage_remaining_ru 590 after usage_seconds merge. F01 async paths and F04 smoke claim/caps unchanged; 39 tests pass. No regressions found in diff.

## 4. Tests/commands

- 39 P5 passed; 212 F8/param/p1/p2/p3 passed; 29 F8 passed; py_compile/diff rc 0; F8 659/121/119/23, delta 258, Settings 477.
- 295 broad не перезапускался полностью; evidence says one env-only subprocess DuplicateHandle. Pre-existing test_ia_inventory::test_no_orphan_tabs падает на base/tip (нет var MODULES =); не регрессия.
- Visual gate не применялся: web/UI в diff нет. Temp probes вне repo; удалены.

## 5. Rows / live

- QAN-REC-IBM-01/02/03 остаются PENDING. Atomic claim/quarantine submit path улучшены, но terminal cursor reconcile блокирует REVIEW IBM-03 и shared lifecycle; IBM-01/02 близки.
- Live remaining: qiskit-ibm-runtime==0.52.1 install/import; owner key/CRN; read-only check (ноль job, usage/RU); bounded smoke real bits; refill->pool->draw; restart/no-resubmit; crash after completed cursor before deposit -> one batch; config rotation old row quarantined; concurrent refill/smoke max_inflight=1; fallback IBM->ANU; UI-07. VERIFIED только после live; никакого VERIFIED по fake/симуляции.

## 6. Итог

Atomic paid-slot claim and config quarantine are real for the tested submit path; no DDL. A new terminal-cursor skip in recovery breaks crash/late recovery and fences the slot, so F02 remains open. Verdict NEEDS_FIXES; after terminal reconcile fix and re-review F02 seam, IBM-01/02/03 can move to REVIEW, then live/VERIFIED.


