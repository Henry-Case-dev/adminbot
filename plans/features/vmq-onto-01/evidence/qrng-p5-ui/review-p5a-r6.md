# QRNG P5A r6 - seam-only review (Arbiter settlement)

- Reviewer: independent subagent; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24 14:20 +12:00.
- Режим: read-only product/tests; artifact - только этот файл в canonical planning master. Без SSH/prod/deploy/release/LLM.
- Reviewed base: f24834478 (r5 evidence), tip: db8aacfaabea39e73a587ac4b4705686fd2aa932, product: 0504ba5ca. Branch fix/qrng-p5a-2026-11-24, remote совпадает, worktree clean.
- Arbiter: 44579f5d3, plans/features/vmq-onto-01/evidence/qrng-p5-ui/arbiter-2026-11-24.md. Exit condition: T1-T5 on one committed candidate; new branch of same seam -> ARCHITECTURE_DECISION_REQUIRED, no sixth patch.
- Prior r5: 6c2d799f0 NEEDS_FIXES (transient result, batch unknown, rotation during recovery).

## JSON verdict

{
  "review": "QRNG P5A r6 - Arbiter one-settlement seam",
  "verdict": "ARCHITECTURE_DECISION_REQUIRED",
  "verdict_scope": "Seam-only review. T1 transient and T2/T5 pass; T3 early-live-claim branch fails; T1 positive-absent bounded retry is missing; live submit still has a separate finish path and is not registered in the recovery registry. This is a new branch of the same IBM row settlement seam, not a local sixth patch.",
  "base": "f24834478",
  "tip": "db8aacfaabea39e73a587ac4b4705686fd2aa932",
  "candidate_product": "0504ba5ca",
  "branch": "fix/qrng-p5a-2026-11-24",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "seam_closed": false,
  "t1_t5": {
    "T1_tag_transient": "PASS: test_tag_lookup_transient_keeps_unresolved; row/cursor unresolved, slot held, sampler 0.",
    "T1_positive_absent_bounded_retry": "FAIL/UNCOVERED: positive empty tag result immediately _settle failed submit_uncertain + cursor failed; no bounded retry/age; live pending probe triggers it.",
    "T2_batch_unknown": "PASS: test_batch_lookup_unknown_is_unresolved_not_completed; unknown -> unresolved/0 batches, absent -> one deposit.",
    "T3_live_overlap": "FAIL: early live submit row (status running, cursor state pending/job_tag, before sampler.run) is settled submit_uncertain by concurrent _recover_ibm_jobs; live sampler later submits, row failed/cursor completed, batches 0. See probe.",
    "T4_rotation": "PARTIAL: recovery result-wait rotation test passes; live submit rotation matrix (before resume/deposit/finish) not covered; root single-owner branch remains.",
    "T5_stale_fence": "PASS: test_stale_checkpoint_and_finish_rejected; stale finish/checkpoint rejected; token/settlement works."
  },
  "blockers": [
    {
      "id": "P5A-R1-F02#live-pending-single-owner",
      "severity": "P1",
      "class": "NEW_BRANCH_ARCHITECTURE",
      "title": "Recovery can settle a live pending submit before sampler.run; live claim is not in the recovery registry/lease",
      "source_refs": [
        "Arbiter 44579f5d3 bounded_action step 4: single owner; submit registers job ID in same registry or recovery only for expired heartbeat/lease",
        "Arbiter T3: live submit + concurrent refill/startup recovery -> 1 sampler, 1 batch, 1 terminal status"
      ],
      "expected": "Live claim owns the row while its lease is fresh; recovery skips live claims or uses the same registry; positive no-job tag result does not settle a fresh live submit; exactly one paid submit reaches sampler.run and one batch settles it.",
      "actual": "_run_durable creates/marks a live claim and _run_on_backend checkpoints cursor state=pending/job_tag before sampler.run (2561-2564). _recover_ibm_jobs scans running rows without a lease/live-claim registry (5766-5817); no job ID + positive empty tag -> _settle_ibm_row(action=failed, reason=submit_uncertain) immediately, cursor failed, slot released. The live claim later checkpoints job ID + completed cursor, _job sees status failed/token same (2270-2277) and aborts before deposit. _finish_claim remains a separate settlement path; live job is not in _ibm_recovering.",
      "repro": "Temp probe: gated FakeSampler.run blocks the live _fetch_batch; row before: status=running, cursor state=pending, job_tag=qrng-p5-<claim>. Concurrent _recover_ibm_jobs -> row status=failed reason=submit_uncertain, cursor failed, recover_started=0. Release sampler: sampler.calls=1, live fetch raises job_in_progress/claim revoked, row status=failed task_failed, cursor job=LIVE1 state=completed, batches=0. The paid job is not settled; slot was released before submit.",
      "disposition": "ARCHITECTURE DECISION, not another local patch. Fix must define one owner/lease for live submit vs recovery (same registry or recovery only expired heartbeat), and positive-absent tag semantics; include T3 early-live branch."
    },
    {
      "id": "P5A-R1-F02#positive-absent-bounded-retry",
      "severity": "P1",
      "class": "KNOWN_ARBITER_STEP_MISSING",
      "title": "Positive empty tag lookup closes submit_uncertain immediately; no bounded retry/job_max_age window",
      "source_refs": [
        "Arbiter 44579f5d3 bounded_action step 1: positive 'no job' + bounded retry до job_max_age -> явный submit_uncertain"
      ],
      "expected": "A successful tag query with no job is retried within a bounded window/age; submit_uncertain is explicit after that, not on first empty result.",
      "actual": "_recover_ibm_jobs resolved is None -> _settle_ibm_row failed submit_uncertain immediately (5817-5823). No attempt/age counter; the same branch settles a live pending claim in the probe.",
      "disposition": "Include in architecture/state-machine decision; not a sixth local patch."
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
      "actual": "Новый key/CRN может сделать refill, но первый smoke до refill/startup блокируется занятым слотом; не paid job, credential-rotation UX.",
      "disposition": "UI/rotation backlog; not F02 acceptance."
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
      "title": "Evidence r6 всё ещё содержит 23/395 наряду с 50/308",
      "repro": "p5a-2026-11-24.md §2: 50/308; RED/GREEN: 23/23, 395/395.",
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
    "Нет живых IBM credentials/QPU: read-only check, smoke, реальные bits, usage/RU, refill->pool->draw, restart/no-resubmit, transient/tag, rotation, fallback IBM->ANU не проверены.",
    "qiskit-ibm-runtime==0.52.1 не установлен локально; production import/install не проверены.",
    "Production/deploy/SSH не выполнялись; deployed SHA/effective config не проверялись.",
    "UI-06/UI-07 не входят в P5A; web/UI не менялись; visual gate неприменим.",
    "50 P5 passed; 212 F8/param/p1/p2/p3 passed; 29 F8; 308 broad не перезапускался полностью (1 env-only subprocess DuplicateHandle). Pre-existing test_ia_inventory::test_no_orphan_tabs падает на base/tip (нет var MODULES = в web/app.js).",
    "Atomic claim uses existing SQLite task_jobs unique partial index idx_task_jobs_coalesce_active; no DDL; task_jobs has no PG table."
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
    {"cmd": "git rev-parse HEAD / origin / status", "result": "db8aacfaa == origin/fix/qrng-p5a-2026-11-24; clean"},
    {"cmd": "py -3 -m pytest tests/test_qrng_p5_ibm_adapter.py -q", "result": "50 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py tests/test_param_catalog.py tests/test_qrng_p1_isolation.py tests/test_qrng_p2_lfdr.py tests/test_qrng_p3_selector.py -q", "result": "212 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py -q", "result": "29 passed"},
    {"cmd": "py_compile changed files", "result": "rc 0"},
    {"cmd": "git diff --check f24834478..db8aacfa", "result": "rc 0"},
    {"cmd": "gen_param_registry_round1025.py --check", "result": "CHECK OK 659"},
    {"cmd": "temp probe live pending + recovery", "result": "row running cursor pending/job_tag; _recover_ibm_jobs settled failed submit_uncertain/cursor failed; sampler=1; live fetch claim revoked; after row failed cursor completed; batches=0"},
    {"cmd": "tests atomic claim/exactly-once/tag/batch/stale/rotation", "result": "test_atomic_claim_two_fetches_one_sampler, test_exactly_once_deposit_by_ibm_job_id, test_tag_lookup_transient..., test_batch_lookup_unknown..., test_stale_checkpoint..., test_rotation_during_recovery... passed in 50"}
  ],
  "rows": {
    "QAN-REC-IBM-01": "PENDING",
    "QAN-REC-IBM-02": "PENDING",
    "QAN-REC-IBM-03": "PENDING",
    "review_decision": "No REVIEW until architecture decision and proof; no sixth local patch."
  },
  "live_blockers": [
    "Owner: API key + full CRN через защищённые поля; не писать в evidence.",
    "Production venv/образ: qiskit-ibm-runtime==0.52.1 install + import/version/latency; без пакета dependency_missing.",
    "Read-only live check: key/CRN/instance/region/backends/queue/usage/RU, ноль job, paid-job count неизменен.",
    "Bounded hardware smoke: реальные bits, job ID/backend/time/shots/usage, deposited=false.",
    "Live refill -> durable IBM batch -> reserve/draw; ANU/LfDR не перезаписаны; provenance/usage.",
    "Live overlap: gated submit/result + concurrent refill/startup recovery -> 1 sampler/1 batch/1 terminal; no live claim settlement before sampler.",
    "Restart mid-job: attach/poll no resubmit; transient result/attach/tag no second paid job; positive-absent bounded retry.",
    "Config rotation matrix; concurrent refill/smoke max_inflight=1; fallback IBM->ANU; UI-07 separate."
  ],
  "rfl": [
    "RFL-P5A6-1: T1 transient, T2 tri-state, T5 stale fence are green; exactly-once batch by deterministic IBM job ID tests green; no DDL.",
    "RFL-P5A6-2: T3 early-live branch fails: live claim is not in recovery registry/lease; recovery settles pending/tag submit before sampler; live submit then runs but no batch. This is the single-owner gap Arbiter step 4.",
    "RFL-P5A6-3: positive empty tag is still immediate submit_uncertain, not bounded retry (Arbiter step 1).",
    "RFL-P5A6-4: T4 recovery rotation passes; live-submit rotation matrix remains part of the same architecture decision.",
    "RFL-P5A6-5: do not request a sixth local patch; Orchestrator must open narrow IBM state-machine architecture decision with this evidence."
  ],
  "next_action": "STOP local patches. Orchestrator records this new branch and assigns a narrow architecture decision for the IBM row state machine: single owner/lease for live submit vs recovery, positive-absent bounded retry, one settlement path for live and recovery. After architecture decision and proof T1-T5 on one committed candidate, re-review only F02 seam. Rows remain PENDING; no REVIEW/VERIFIED now."
}
## 1. Seam status

- New code has a real `_settle_ibm_row`: quarantine bump+finish+cursor, completed/failed/cancelled finish+cursor, fencing_token on finish/checkpoint, tri-state `_ibm_batch_exists`, deterministic `ibm_<sha256(job)>` batch_id, tag transient raises. Tests T1 transient, T2 unknown, T3 post-submit atomic/concurrent, T4 recovery rotation, T5 stale pass.
- Arbiter single-owner step is not implemented for the live claim. `_run_durable` keeps a separate `_finish_claim`; live claim is not registered in `_ibm_recovering`; `_recover_ibm_jobs` scans running rows without lease. The live submit checkpoints cursor pending/job_tag before `sampler.run`, so recovery can settle it as submit_uncertain before any job exists.

## 2. Exact new branch + probe

- Live `_fetch_batch` claim row running; `_run_on_backend` checkpoints state=pending, job_tag; FakeSampler.run gated.
- Concurrent `_recover_ibm_jobs`: no job ID, tag query returns positive empty, `_settle_ibm_row(action=failed, reason=submit_uncertain)` -> row failed, cursor failed, recover_started=0.
- Release sampler: sampler.calls=1; live `_job` sees status failed/token same and raises claim revoked; row failed/task_failed, cursor job=LIVE1 state=completed, batches=0. Paid job not settled; slot was released before submit. This is T3 early-live branch, not covered by atomic-claim/concurrent tests.

## 3. T1-T5 results

- T1 transient PASS; positive-absent bounded retry missing (immediate submit_uncertain).
- T2 unknown PASS; unknown unresolved, absent deposit.
- T3 post-submit atomic/concurrent tests PASS; early-live branch FAIL.
- T4 recovery-rotation test PASS; live-submit matrix not covered.
- T5 stale fence PASS.
- 50/212/29; py_compile/diff rc0; F8 659; no DDL. 308 broad not fully rerun; pre-existing IA failure base-bound.

## 4. Decision and boundaries

- Per Arbiter exit condition, a new branch of the same settlement seam after the bounded action requires architecture decision, not a sixth local patch. Exact branch: live claim pending/tag is settled by recovery; missing single owner/lease; positive-absent retry. Orchestrator should record evidence and assign narrow IBM state-machine architecture decision.
- Rows QAN-REC-IBM-01/02/03 remain PENDING; no REVIEW now. VERIFIED only after live package/credentials/read-only check/smoke/refill/restart/transient/rotation/fallback and one settlement proof.
- No deploy/SSH/LLM; web/UI unchanged; visual gate not applicable. Temp probe outside repo; removed.

## 5. Итог

T1 transient/T2/T5 are closed; exactly-once deposit by deterministic batch ID and fencing are real. T3 early-live and positive-absent bounded retry expose a new branch of the same seam; no local patch. Verdict ARCHITECTURE_DECISION_REQUIRED; stop local patches; rows PENDING.

