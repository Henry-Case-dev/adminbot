# QRNG P5A r7 - seam-only review (Architect state machine)

- Reviewer: independent subagent; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24 14:35 +12:00.
- Режим: read-only product/tests; artifact - только этот файл в canonical planning master. Без SSH/prod/deploy/release/LLM.
- Reviewed base: db8aacfaa, tip: 100d997add3b8aa9c0cd50905764a5909cb8a59b, product: cc085f885, test: c2b54a92d. Branch fix/qrng-p5a-2026-11-24, remote совпадает, worktree clean.
- Architect decision: 988e6af34, arch-ibm-state-machine-2026-11-24.md. Arbiter: 44579f5d3. Prior r6: 227519545 ARCHITECTURE_DECISION_REQUIRED.
- Exit condition: T1-T6/S1/S2 on one committed candidate; any new branch of same settlement/lease seam -> ARCHITECTURE_DECISION_REQUIRED, no patch.

## JSON verdict

{
  "review": "QRNG P5A r7 - architect IBM row state machine",
  "verdict": "ARCHITECTURE_DECISION_REQUIRED",
  "verdict_scope": "Seam-only. T1 transient/positive-absent, T2 tri-state, T5 stale, T6 liveness, S1/S2 barriers and recovery happy paths pass. Two new branches of the same lease/settlement seam remain: live S3 transient result/attach settles failed and releases the slot; live config rotation is quarantined before live lease check despite fresh heartbeat. Do not patch further; architecture decision required.",
  "base": "db8aacfaa",
  "tip": "100d997add3b8aa9c0cd50905764a5909cb8a59b",
  "candidate_product": "cc085f885",
  "test_commit": "c2b54a92d",
  "branch": "fix/qrng-p5a-2026-11-24",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "seam_closed": false,
  "t1_t6_s1_s2": {
    "S1_prepared_barrier": "PASS: save failure -> abandoned_before_submit, sampler 0.",
    "S2_submit_barrier": "PASS: strict submitting checkpoint; save failure -> no sampler.",
    "S2_takeover_between_checkpoint_and_submit": "PASS: token/lease recheck -> claim_revoked, sampler 0, row interrupted.",
    "T1_tag_transient": "PASS: test_tag_lookup_transient_keeps_unresolved; unresolved/slot held/sampler 0.",
    "T1_positive_absent": "PASS: test_positive_absent_tag_waits_until_submit_bound; unresolved until bound, one submit_uncertain.",
    "T2_batch_tri_state": "PASS: test_batch_lookup_tristate/unknown; unknown unresolved, absent deposit, exists no duplicate.",
    "T3_live_overlap_happy": "PASS for fresh live skip and S2 takeover tests; live S3 transient result error FAIL (new branch).",
    "T4_rotation": "PASS for recovery rotation tests; live config rotation FAIL (new branch).",
    "T5_stale_fence": "PASS: stale checkpoint/finish rejected, token bump.",
    "T6_liveness": "PASS: ancient job horizon, ancient queued submit_uncertain, ancient completed batch settles."
  },
  "blockers": [
    {
      "id": "P5A-R1-F02#live-s3-transient",
      "severity": "P1",
      "class": "NEW_BRANCH_ARCHITECTURE",
      "title": "Live S3 result/attach transient settles row failed and releases slot; next refill pays a second job",
      "source_refs": [
        "Architect 988e6af34 §6.1: _run_durable exception/cancel -> settle(..., cursor_policy=auto); S2/S3 transient keeps unresolved",
        "Architect §5: one settlement; no terminal on transient result/attach"
      ],
      "expected": "Live result/attach/network transient after job ID leaves row/cursor unresolved, slot held, retries attach; no second paid submit.",
      "actual": "_run_durable except IbmError (2486-2514) handles result error with job_state=completed through the generic else -> _settle_claim(failed) with cursor; _ibm_settle_job writes cursor failed, row failed, releases slot. No cursor_policy=keep. The recovery path has transient handling, live path does not.",
      "repro": "Temp probe: live client.fetch with FakeJob.status=DONE, result() raises RuntimeError('temporary result read failure'). Row status=failed reason=provider_unavailable, cursor state=failed, batches=0. Next refill_if_needed -> provider=ibm_quantum completed, sampler_calls=2, batches=1. Old paid DONE result lost." ,
      "disposition": "Architecture decision: live S3 transient result/attach must use keep/unresolved and hold the slot, not terminal settlement. No local patch."
    },
    {
      "id": "P5A-R3-F01#live-config-quarantine",
      "severity": "P1",
      "class": "NEW_BRANCH_ARCHITECTURE",
      "title": "Recovery quarantines a live running row with old config_fp before live lease check",
      "source_refs": [
        "Architect 988e6af34 config_isolation: live rows are never quarantined mid-flight; quarantine only non-live",
        "Architect T4 live rotation matrix"
      ],
      "expected": "A running row with fresh heartbeat + capture token is live; recovery skips it entirely (including old config_fp quarantine) until lease expiry.",
      "actual": "_recover_ibm_jobs checks cursor.config_fp != current and calls _quarantine_ibm_row before _takeover_ibm_row/live check (6117-6131). A live running row with fresh heartbeat and old config_fp is settled failed/config_changed/quarantined; token bump. Live owner later cannot deposit; paid result lost.",
      "repro": "Temp probe: row status=running, heartbeat_at=now, cursor job=LIVE state=submitted config_fp=old; _recover_ibm_jobs with current new key -> started=0, row failed reason=config_changed, cursor state=failed quarantined=true. Live lease was fresh; should have been skipped.",
      "disposition": "Architecture decision: enforce live check before any config quarantine; only non-live rows quarantine. No local patch."
    }
  ],
  "nonblocking": [
    {
      "id": "P5A-R7-N01",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "Queued claim younger than stale is taken over immediately",
      "repro": "_takeover_ibm_row handles status queued without age check; architecture S0 says queued >= stale -> abandoned, younger skip. Fresh enqueue/mark window can be interrupted; no paid job, but retry/liveness.",
      "expected": "Young queued claim not taken over.",
      "actual": "Immediate interrupted+token+1; no sampler; slot held until bound.",
      "disposition": "Nonblocking liveness/architecture residual; not F02 paid-job branch."
    },
    {
      "id": "P5A-R4-N01",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "Smoke path не вызывает recovery для старой config row с running claim",
      "repro": "Smoke path uses _ibm_skip_reason/_ibm_active_jobs; old config row filtered, no recovery kick; claim slot job_in_progress until refill/startup.",
      "expected": "Recovery kick before smoke.",
      "actual": "No paid job, rotation UX only.",
      "disposition": "UI/rotation backlog."
    },
    {
      "id": "P5A-R1-N01",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "F8 provenance note Settings 472->924",
      "repro": "tests/fixtures/round1025/f8_baseline.json; actual Settings 477; F8 counts 659/121/119/23/delta 258.",
      "expected": "Settings 472->477.",
      "actual": "Doc-only.",
      "disposition": "Doc reissue."
    },
    {
      "id": "P5A-R1-N02",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "Evidence r7 всё ещё содержит 23/395 наряду с 63/321",
      "repro": "p5a-2026-11-24.md §2: 63/321; RED/GREEN: 23/23, 395/395.",
      "expected": "One actual count.",
      "actual": "Doc-only inconsistency.",
      "disposition": "Doc fix."
    },
    {
      "id": "P5A-R1-N03",
      "severity": "P2",
      "class": "BACKLOG_ONLY",
      "title": "instance/region/channel остаются SECRET_VALUE из-за категории keys",
      "repro": "param_catalog IBM-поля; settings_view protected -> value_exposed=False. UI-07 constraint.",
      "expected": "Owner sees instance/region/channel; key/CRN masked.",
      "actual": "Backend P5A not broken; UI-07 reads defaults/check DTO.",
      "disposition": "UI-07/backlog."
    },
    {
      "id": "P5A-R1-N04",
      "severity": "P3",
      "class": "BACKLOG_ONLY",
      "title": "PRNG-trap test слабый",
      "repro": "monkeypatch random.Random; IBM tract has no random/secrets/numpy.",
      "expected": "Trap on PRNG addition.",
      "actual": "Passes without real prohibition.",
      "disposition": "Strengthen later."
    }
  ],
  "not_verified": [
    "Нет живых IBM credentials/QPU: read-only check, smoke, реальные bits, usage/RU, refill->pool->draw, restart/no-resubmit, transient/tag, rotation, fallback IBM->ANU не проверены.",
    "qiskit-ibm-runtime==0.52.1 не установлен локально; production import/install не проверены.",
    "Production/deploy/SSH не выполнялись; deployed SHA/effective config не проверялись.",
    "UI-06/UI-07 не входят в P5A; web/UI не менялись; visual gate неприменим.",
    "63 P5 passed; 212 F8/param/p1/p2/p3 passed; 29 F8; 321 broad не перезапускался полностью. Pre-existing test_ia_inventory::test_no_orphan_tabs падает на base/tip (нет var MODULES = в web/app.js).",
    "Atomic claim/exactly-once/tristate/fencing tests pass; no DDL; task_jobs SQLite unique partial index used."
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
    {"cmd": "git rev-parse HEAD / origin / status", "result": "100d997ad == origin/fix/qrng-p5a-2026-11-24; clean"},
    {"cmd": "py -3 -m pytest tests/test_qrng_p5_ibm_adapter.py -q", "result": "63 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py tests/test_param_catalog.py tests/test_qrng_p1_isolation.py tests/test_qrng_p2_lfdr.py tests/test_qrng_p3_selector.py -q", "result": "212 passed"},
    {"cmd": "py -3 -m pytest tests/test_round1025_f8_registry.py -q", "result": "29 passed"},
    {"cmd": "py_compile changed files", "result": "rc 0"},
    {"cmd": "git diff --check db8aacfaa..100d997ad", "result": "rc 0"},
    {"cmd": "gen_param_registry_round1025.py --check", "result": "CHECK OK 659"},
    {"cmd": "temp probe live S3 result transient", "result": "row failed/provider_unavailable cursor failed batches=0; next refill ibm_quantum completed sampler_calls=2 batches=1"},
    {"cmd": "temp probe live old-config quarantine", "result": "running fresh heartbeat cursor config_fp=old -> row failed/config_changed cursor failed quarantined; started=0"}
  ],
  "rows": {
    "QAN-REC-IBM-01": "PENDING",
    "QAN-REC-IBM-02": "PENDING",
    "QAN-REC-IBM-03": "PENDING",
    "review_decision": "No REVIEW; two new lease/settlement branches require architecture decision and proof. No sixth local patch."
  },
  "live_blockers": [
    "Owner: API key + full CRN через защищённые поля; не писать в evidence.",
    "Production venv/образ: qiskit-ibm-runtime==0.52.1 install + import/version/latency; без пакета dependency_missing.",
    "Read-only live check: key/CRN/instance/region/backends/queue/usage/RU, ноль job, paid-job count неизменен.",
    "Bounded hardware smoke: реальные bits, job ID/backend/time/shots/usage, deposited=false.",
    "Live refill -> durable IBM batch -> reserve/draw; ANU/LfDR не перезаписаны; provenance/usage.",
    "Restart mid-job attach/poll no resubmit; transient result/attach/tag no second paid job; live S3 transient keep unresolved.",
    "Rotation matrix incl. live row before/at/after submit; live row not quarantined while lease fresh; no mix.",
    "Fallback IBM->ANU; concurrent max_inflight=1; UI-07 separate."
  ],
  "rfl": [
    "RFL-P5A7-1: S1/S2 strict barriers, T1 positive-absent, T2 tri-state, T5 stale, T6 liveness, recovery rotation pass; one module settlement + exactly-once deposit implemented.",
    "RFL-P5A7-2: live S3 transient result/attach is still terminal (failed slot release) -> second paid job; new branch.",
    "RFL-P5A7-3: live config rotation quarantines a fresh live row before lease check -> new branch.",
    "RFL-P5A7-4: no sixth local patch; Orchestrator/Architect narrow IBM state-machine decision required.",
    "RFL-P5A7-5: no live account/QPU/package; no VERIFIED on fake; pre-existing IA failure base-bound."
  ],
  "next_action": "STOP local patches. Orchestrator records the two new branches and assigns a narrow architecture decision: live S3 transient keep/unresolved, and live lease before config quarantine. After decision + T1-T6 proof on one committed candidate, re-review only F02 seam. Rows remain PENDING; no REVIEW/VERIFIED now."
}
## 1. Что проверено

- S1: prepared strict checkpoint after mark_running; failure -> abandoned_before_submit, sampler 0.
- S2: submitting checkpoint immediately before sampler.run; lease/token recheck; takeover between S2 and submit -> claim_revoked/sampler 0; S2 remains durable.
- T1 transient and positive-absent bounded; T2 tri-state; T5 stale fence; T6 horizon/queued/completed batch pass.
- One module-level settlement `_ibm_settle_job`; live `_finish_claim` removed; deterministic `ibm_<sha256(job)>`; fencing token on checkpoint/finish; no DDL.
- 63 P5 passed; 212 F8/param/p1/p2/p3; 29 F8; py_compile/diff rc 0; F8 659.

## 2. New branches

### P5A-R1-F02#live-s3-transient
Live `_run_durable` except IbmError still sends generic result/attach error to `_settle_claim(failed)` with cursor; `_ibm_settle_job` writes cursor failed/row failed and releases slot. Probe with FakeJob.result RuntimeError: row failed/provider_unavailable, batches 0; next refill IBM completed sampler_calls=2, batches=1. Recovery path keeps transient unresolved; live path does not. Architecture §6.1 requires cursor_policy=auto (S2/S3 keep). New branch.

### P5A-R3-F01#live-config-quarantine
`_recover_ibm_jobs` checks cursor.config_fp != current and calls `_quarantine_ibm_row` before `_takeover_ibm_row`/live check. Probe: running fresh heartbeat cursor config_fp=old -> row failed/config_changed/cursor failed/quarantined, started=0. Architecture config_isolation says live rows never quarantined mid-flight; should skip until lease expiry. New branch.

## 3. Tests

- 63 P5 passed; 212 F8/param/p1/p2/p3; 29 F8; pycompile/diff; F8 659; 321 broad not fully rerun. Pre-existing test_ia_inventory::test_no_orphan_tabs base-bound.
- No DDL; only mca_random_source.py + tests + evidence.
- Temp probes outside repo; removed; no deploy/SSH/LLM; visual gate not applicable.

## 4. Rows/live

- QAN-REC-IBM-01/02/03 remain PENDING; no REVIEW until architecture decision and proof. VERIFIED only live: package/install, key/CRN read-only 0 job, bounded smoke, refill->pool->draw, restart attach/no-resubmit, transient result/attach/tag, live+recovery overlap, rotation live matrix, fallback IBM->ANU, concurrent max_inflight=1.
- Per Architect/Arbiter: any new branch of same seam after this requires architecture, not another local patch. Stop local changes.

## 5. Итог

S1/S2/T1/T2/T5/T6 and recovery happy paths are real; exactly-once/fencing implemented. Live S3 transient and live config quarantine are new branches of the same lease/settlement seam. Verdict ARCHITECTURE_DECISION_REQUIRED; rows PENDING; stop patches.

