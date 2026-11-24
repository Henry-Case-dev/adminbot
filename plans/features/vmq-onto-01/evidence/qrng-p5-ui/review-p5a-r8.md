# QRNG P5A r8 - seam-only re-review (live lease / settlement amendment)

- Reviewer: independent role; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24 13:15 +12:00.
- Режим: read-only product/tests; artifact - только этот файл в canonical planning master. Без SSH/prod/deploy/release/LLM.
- Reviewed base: `100d997ad`; tip `d4771476109df0f5cd932242f49c24a6d2c12b19`; product+test `efc781d73`; branch `fix/qrng-p5a-2026-11-24`; remote совпадает; worktree clean.
- Architect: `ae4963fc2` (`arch-ibm-live-lease-2026-11-24.md`); prior r7: `ad6d37c45` (`review-p5a-r7.md`, ARCHITECTURE_DECISION_REQUIRED); Arbiter: `44579f5d3`.
- Строки `QAN-REC-IBM-01/02/03` = PENDING; все три `live_required=true`, `live_when=postdeploy`.

## JSON verdict

{
  "review": "QRNG P5A r8 - live S2/S3 park and lease-before-config-quarantine",
  "verdict": "APPROVED_FOR_LIVE_PREP",
  "verdict_scope": "Seam-only approval of the F02 live lease/settlement correction. No deploy, release, live QPU or VERIFIED. QAN-REC-IBM-01/02/03 may move to REVIEW; VERIFIED remains live/postdeploy-only.",
  "candidate": {
    "base": "100d997ad",
    "tip": "d4771476109df0f5cd932242f49c24a6d2c12b19",
    "product_and_test": "efc781d73",
    "docs": "d47714761",
    "branch": "fix/qrng-p5a-2026-11-24",
    "remote_matches": true,
    "worktree_clean": true
  },
  "architect": "ae4963fc2",
  "prior_review": "ad6d37c45",
  "seam_closed": true,
  "f02_closed": true,
  "new_seam_branch": false,
  "prior_findings": [
    {
      "id": "P5A-R1-F02#live-s3-transient",
      "status": "RESOLVED",
      "evidence": "Independent probe on r8: live DONE + first result() RuntimeError -> row interrupted/provider_unavailable, cursor state=completed with job LIVEERR, batches 0, slot held; recovery -> one batch, row completed/recovered, sampler_calls=1. Test test_live_result_error_keeps_claim_and_recovers_once asserts the same and sampler stays 1. No terminal write for a non-definitive live S3 outcome; no second paid job."
    },
    {
      "id": "P5A-R3-F01#live-config-quarantine",
      "status": "RESOLVED",
      "evidence": "Independent probe on r8: running old-fp row with fresh heartbeat -> recovery started=0, status running, token unchanged, no quarantined cursor; after heartbeat aged -> started=0, failed/config_changed, token +2 (takeover + quarantine), cursor failed+quarantined. Test test_live_config_rotation_skips_live_then_quarantines also asserts service.job_calls=0 and old token cannot settle. Fresh live row is no longer quarantined before the lease check."
    }
  ],
  "matrix": {
    "S1_prepared_barrier": "PASS: prepared save failure -> abandoned_before_submit, sampler 0.",
    "S2_submit_barrier": "PASS: strict submitting checkpoint; token/lease recheck before sampler; save failure -> no sampler.",
    "T1_tag_transient": "PASS: unresolved/slot held/sampler 0; tag evidence preserved.",
    "T1_positive_absent": "PASS: positive-absent bounded by submit_bound; exactly one submit_uncertain.",
    "T2_batch_tristate": "PASS: unknown -> unresolved; absent -> one deposit; exists -> no duplicate.",
    "T3_live_overlap": "PASS: fresh live skipped; S2 takeover -> no sampler; live S3 result error parks and recovers one batch.",
    "T4_rotation": "PASS: fresh old-fp live skipped/token unchanged; stale old-fp takeover+quarantine; recovery rotation no config mix; old-fp live deposit retained and not re-drawn under new fp.",
    "T5_stale_fence": "PASS: stale checkpoint/finish rejected, token bump, cursor not resurrected.",
    "T6_liveness": "PASS: ancient horizon, queued submit_uncertain, ancient completed batch settles completed.",
    "live_s2_cancel": "PASS: interrupted + cursor submitting/tag, slot held; aged bound -> one submit_uncertain, sampler 1.",
    "live_deposit_error": "PASS: interrupted + cursor completed/job; recovery deposits exactly one batch.",
    "live_timeout_then_done": "PASS: interrupted + cursor expired/job; late DONE -> one batch, sampler 1.",
    "exactly_once_deposit": "PASS: deterministic ibm_<sha256(job)> batch id; concurrent/second deposit resolves to one batch; tests assert batches=1 and sampler.calls=1.",
    "config_lease_authority": "PASS: config mismatch now calls _takeover_ibm_row first; taken=None -> skip (no quarantine, no token bump); stale/non-live -> takeover then quarantine."
  },
  "independent_probes": [
    {
      "id": "r8-live-s3-result-error",
      "setup": "Temp probe outside the repo, fake IBM service/sampler, max_inflight=1, current r8 code; job status DONE, first result() raises RuntimeError('temporary result read failure').",
      "observed": "IbmError provider_unavailable stage=result; row interrupted/provider_unavailable; cursor state=completed, job=LIVEERR, submitted_at/config_fp/job_tag preserved; batches=0; recovery -> row completed/recovered, batches=1, sampler_calls=1.",
      "conclusion": "r7 branch closed: non-definitive live S3 result failure parks its own claim, preserves job evidence and the slot; recovery performs the only settlement and deposits once."
    },
    {
      "id": "r8-live-config-rotation",
      "setup": "Temp probe outside the repo, row running with heartbeat_at=now, cursor submitted, job LIVECFG, config_fp=old; current key new. Then heartbeat aged by 3600s.",
      "observed": "Fresh: started=0, status=running, fencing_token=0, no quarantined. Stale: started=0, status=failed, reason=config_changed, fencing_token=2, cursor state=failed + quarantined=true.",
      "conclusion": "r7 branch closed: fresh-heartbeat live owner is skipped before any config quarantine; only a taken non-live row is quarantined (takeover token+1, quarantine token+2). No attach and no batch in both cases."
    }
  ],
  "blockers": [],
  "nonblocking": [
    {
      "id": "P5A-R8-N01",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "Settlement/quarantine cursor and finish are two writes; a finish failure after the quarantine cursor can leave a skipped interrupted row",
      "repro": "Static read, mca_random_source.py:1754-1769: save_checkpoint(quarantined cursor) then store.finish. Recovery skips cursor.quarantined at 6153-6154. If finish fails after the cursor write, the row stays interrupted with quarantined=true and the IBM slot remains held.",
      "expected": "A failed finish after quarantine should not leave a cursor that makes recovery skip the row forever.",
      "actual": "Pre-existing two-write ordering; r8 explicitly froze _ibm_settle_job. Requires a DB write failure between the two writes; not observed in tests/probes and not a new r8 branch.",
      "disposition": "Static-only residual, backlog; no change in this slice."
    },
    {
      "id": "P5A-R7-N01",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "Young queued claim can be taken over immediately",
      "repro": "_takeover_ibm_row handles queued without an age check; architecture S0 says young queued should be skipped. No paid job, sampler 0.",
      "expected": "Young queued remains until stale.",
      "actual": "Immediate interrupted + token+1; slot held until bound.",
      "disposition": "Backlog liveness residual; not the F02 paid-job branch."
    },
    {
      "id": "P5A-R4-N01",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "Smoke path does not kick recovery for an old-config running claim",
      "repro": "Smoke uses _ibm_skip_reason/_ibm_active_jobs; old-config row filtered, no recovery kick; slot stays job_in_progress until refill/startup.",
      "expected": "Recovery kick before smoke.",
      "actual": "No paid job; rotation UX only.",
      "disposition": "UI/rotation backlog."
    },
    {
      "id": "P5A-R1-N01",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "F8 provenance note says Settings 472->924 while actual Settings is 477",
      "repro": "tests/fixtures/round1025/f8_baseline.json lines 90-91; actual import shows Settings fields 477; F8 check reports 659/121/119/23 and delta 258.",
      "expected": "Provenance note matches actual Settings count.",
      "actual": "Doc-only drift.",
      "disposition": "Doc fix later."
    },
    {
      "id": "P5A-R1-N02",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "Evidence keeps historical RED/GREEN counts 23/23 and 395/395 next to current 68/279",
      "repro": "p5a-2026-11-24.md section 2 lists 68/279 as current, then RED/GREEN 23/23 and 395/395; the latter are historical harness counts, not the current suite.",
      "expected": "Clearly label historical vs current counts.",
      "actual": "Doc-only ambiguity.",
      "disposition": "Doc clarification later."
    },
    {
      "id": "P5A-R1-N03",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "instance/region/channel remain SECRET_VALUE because they live in the keys category",
      "repro": "param_catalog IBM fields; settings_view protected -> value_exposed=false. UI-07 constraint.",
      "expected": "Owner sees instance/region/channel; key/CRN masked.",
      "actual": "Backend P5A not broken; UI-07 must use defaults/check DTO.",
      "disposition": "UI-07/backlog."
    },
    {
      "id": "P5A-R1-N04",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "PRNG-trap test is weak",
      "repro": "monkeypatch random.Random; the IBM tract has no random/secrets/numpy usage, so the test passes without a real prohibition.",
      "expected": "Failure when a PRNG is added to the IBM tract.",
      "actual": "No real trap.",
      "disposition": "Strengthen later."
    }
  ],
  "not_verified": [
    "Real IBM credentials/QPU: no read-only account check, no hardware smoke, no real measurement bits, no queue/usage/RU; live QPU path unverified.",
    "qiskit-ibm-runtime==0.52.1 is not installed/imported here; production package path unverified.",
    "No deploy/SSH/prod checks: deployed SHA, effective config, restart attach with real jobs unverified.",
    "UI-06/UI-07 and the visual gate are outside this F02 seam; web/UI was not exercised.",
    "Live fallback IBM->ANU, max_inflight=1, late real result and live rotation matrix remain postdeploy checks.",
    "All QAN-REC-IBM-01/02/03 rows are live_required=true/postdeploy; none can be VERIFIED by this review."
  ],
  "rows": {
    "QAN-REC-IBM-01": "REVIEW_ELIGIBLE",
    "QAN-REC-IBM-02": "REVIEW_ELIGIBLE",
    "QAN-REC-IBM-03": "REVIEW_ELIGIBLE",
    "review_decision": "Move PENDING -> REVIEW after this seam approval; no VERIFIED without deploy and live evidence."
  },
  "scope": {
    "product_files": ["services/mca_random_source.py"],
    "test_files": ["tests/test_qrng_p5_ibm_adapter.py"],
    "evidence_files": ["plans/features/vmq-onto-01/evidence/qrng-p5-ui/p5a-2026-11-24.md"],
    "no_ddl_migrations": true,
    "no_task_supervisor_changes": true,
    "no_web_ui_changes": true,
    "no_new_registry_flags_service": true,
    "no_second_settlement_writer": true
  },
  "commands": [
    {"cmd": "py -3 -m pytest tests/test_qrng_p5_ibm_adapter.py -q", "result": "68 passed, 2 warnings"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py tests/test_param_catalog.py tests/test_qrng_p1_isolation.py tests/test_qrng_p2_lfdr.py tests/test_qrng_p3_selector.py -q", "result": "212 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py -q", "result": "29 passed"},
    {"cmd": "py -3 -m pytest tests/test_qrng_p5_ibm_adapter.py -q -k \"live_result_error or live_deposit_error or live_cancel_after_s2 or live_config_rotation or live_result_deposits_old_fp or live_timeout\"", "result": "6 passed, 62 deselected"},
    {"cmd": "py -3 -m pytest tests/test_mca10a_random_source_block_c_round1037.py tests/test_mca10a_random_source_block_d_round1037.py -q", "result": "33 passed"},
    {"cmd": "py -3 -m py_compile services/mca_random_source.py tests/test_qrng_p5_ibm_adapter.py", "result": "rc 0"},
    {"cmd": "git diff --check 100d997ad..d47714761", "result": "rc 0"},
    {"cmd": "py -3 tools/gen_param_registry_round1025.py --check", "result": "CHECK OK: реестр 659 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны"}
  ]
}

## 1. Что именно проверено

- Прочитан diff `100d997ad..d47714761`: изменены только `services/mca_random_source.py`, `tests/test_qrng_p5_ibm_adapter.py` и evidence; DDL/схемы/`task_supervisor`/web/UI не менялись.
- `_run_durable`: добавлены `_post_submit` и `_keep_claim`; CancelledError, non-definitive `IbmError` после S2, generic exception и `no_result` теперь паркуют собственную running-строку через существующий `_ibm_park_row` (interrupted, token+1, cursor не переписывается). Terminal остаётся только для IBM failed/cancelled, явного pre-submit без S2-доказательства и recovery-исходов.
- `_recover_ibm_jobs`: в config-mismatch блоке сначала вызывается `_takeover_ibm_row`; `taken is None` -> `continue` без quarantine/token bump; только taken non-live row уходит в `_quarantine_ibm_row`. Порядок блока (до общего takeover/singleflight) сохранён.
- `_ibm_settle_job`/`_ibm_park_row`/`_takeover_ibm_row` не менялись; второго settlement-writer нет; `_settle_claim` по-прежнему один terminal-вход на путь.
- Пять новых live-тестов прочитаны построчно: они проверяют отрицательные исходы (`job_calls=0`, `batches=[]`, token не изменён), а не только happy path. `test_live_timeout_then_done_recovers_once` обновлён с `failed` на `interrupted` + cursor expired/job.
- Проверены реальные assertions: interrupted + completed/job для result/deposit error; submitting/tag + bound для cancel; fresh skip/stale takeover+quarantine; old-fp deposit после ротации; `sampler.calls == 1` во всех live-кейсах.

## 2. Независимые probes (не только тесты)

Оба probe запускались на фактическом r8 worktree, с fake IBM client и временной SQLite вне репозитория; product/tests не редактировались.

1. **Live S3 result error** (сценарий r7-блокера). `FakeJob.status()=DONE`, первый `result()` -> `RuntimeError`. Итог: `IbmError(provider_unavailable, stage=result)`; row `interrupted`, cursor `state=completed`, `job=LIVEERR`; batches 0; recovery -> row `completed/recovered`, batches 1, `sampler_calls=1`. Это закрывает потерю paid DONE и второй paid job.
2. **Live config rotation** (сценарий r7-блокера). Row `running`, `heartbeat_at=now`, cursor `submitted`, `job=LIVECFG`, `config_fp=old`, текущий key новый. Fresh: `started=0`, row `running`, token 0, `quarantined` нет. После старения heartbeat: `started=0`, row `failed/config_changed`, token 2 (takeover + quarantine), cursor `failed + quarantined=true`. Fresh live row больше не карантинится до lease check.

Ограничение: это fake-клиент, не реальный IBM QPU; probes подтверждают seam-поведение кода, но не live-контракт.

## 3. Тесты и регрессия

- P5A: **68 passed** (было 63; +5 live-тестов).
- F8/param/P1/P2/P3: **212 passed**; отдельно F8: **29 passed**.
- Новые live-кейсы: **6 passed** (включая timeout).
- mca10a block C/D: **33 passed** (дополнительная проверка random-source regression).
- `py_compile` rc 0; `git diff --check` rc 0; `gen_param_registry --check` CHECK OK 659; Settings 477; F8 counts 659/121/119/23.
- Тесты не подменяют live: все IBM-строки остаются `live_required=true`/`postdeploy`.

## 4. Findings

- **P5A-R1-F02#live-s3-transient - RESOLVED.** Probe + test: park, cursor/job preserved, slot held, recovery deposits once, sampler 1.
- **P5A-R3-F01#live-config-quarantine - RESOLVED.** Probe + test: fresh heartbeat skip/token unchanged; stale takeover then quarantine token+2; no attach.
- **P5A-R8-N01 - BACKLOG_ONLY (P3).** Два write в `_ibm_settle_job`: cursor затем finish; при сбое finish после quarantine-cursor строка останется interrupted+quarantined и будет пропущена recovery. Требует DB-сбоя между записями; r8 явно не меняет `_ibm_settle_job`; не новый branch и не блокер.
- **P5A-R7-N01 / P5A-R4-N01 / P5A-R1-N01..N04 - остаются BACKLOG_ONLY** (young queued takeover; smoke recovery kick; F8 Settings 472->924 vs 477; historical RED/GREEN vs current counts; instance/region/channel secret; weak PRNG trap). Ни один не является нарушением F02-контракта.

## 5. Что остаётся live / VERIFIED

Live-часть не проверялась: нет IBM credentials/CRN, QPU, квоты, установленного `qiskit-ibm-runtime==0.52.1`; не было deploy/SSH. Поэтому не подтверждены read-only account check, hardware smoke, реальные measurement bits, RU/usage, restart attach после рестарта, live rotation matrix, fallback IBM->ANU и `max_inflight=1` на реальном сервисе. UI-06/07 и visual gate в этот seam не входят.

Строки `QAN-REC-IBM-01/02/03` можно перевести в **REVIEW**, но не в **VERIFIED**: все три `live_required=true`, `live_when=postdeploy`.

## 6. Limitations

- Fake-клиент и локальная SQLite; production SQLite/Postgres, реальные таймауты IBM и сеть не воспроизводились.
- Независимые probes проверяют два конкретных r7-сценария; остальные live-кейсы подтверждены тестами с реальными assertions, но не отдельными runtime-probe.
- Артефакт фиксирует только seam; release/deploy/VERIFIED остаются за отдельными gates.
