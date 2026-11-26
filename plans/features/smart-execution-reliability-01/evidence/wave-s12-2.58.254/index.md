# S12 wave — postdeploy evidence на 2.58.254 (`S12-WAVE-258254`)

- **Роль:** DevOps, evidence-only. Продукт, тесты, миграции, настройки, карты,
  `progress_scope.json` и `workflow_state.md` не менялись. Деплоя, бампа версии,
  рестарта и записей в production-данные не было.
- **Production:** `10f389d74674edb7b743384e0a0695e825189f43` = **2.58.254**,
  `HEAD` detached, manifest `version=2.58.254`, `/healthz` 200,
  `NRestarts=0` (проверено на 2026-11-26T23:38:12Z).
- **Окно:** server UTC `2026-11-26T22:10:25Z` … `2026-11-26T23:39:02Z`
  (локальная дата сдачи — 2026-11-27).
- **План:** `../next-increment-plan-2026-11-27.md`
  sha256 `2fa3fb9dc5385602ec9e95ebd89ee755d717302230850cb2dcc34ecfe216a698`.
- **Корректива:** эта версия — ответ на `review-r1.md`
  (sha256 `7f09cbbf2df9b0a5d5fa56fb9ed1010c2c9de6bec2e592d8f83352ef0e585ada`,
  NEEDS_FIXES). Что именно исправлено — `consolidation.md`.
- **Follow-up:** `provider-followup-2026-11-27.md`
  (sha256 `0ca09e27b634b1b35eeb42bd1da186a136ad5a387bdf83c31ade131fee99e7d7`);
  его артефакты не переписывались.
- **Принцип:** каждая проверка должна падать на прежней линии; `evidence_class`
  не повышается. **У каждого утверждения ниже есть метка
  `production | controlled | not_observable_in_production`.**
  **Вердикты — кандидатские; VERIFIED ставит Reviewer/PM по картам.**

## 1. Machine-readable вердикты

```json
{
  "wave": "S12-WAVE-258254",
  "deployed_sha": "10f389d74674edb7b743384e0a0695e825189f43",
  "deployed_version": "2.58.254",
  "verified_at_utc": "2026-11-26T23:39:02Z",
  "verdict_vocabulary": ["VERIFIED_CANDIDATE", "NOT_SATISFIED", "UNVERIFIABLE"],
  "provider": {
    "probe_401": "PROBE ARTIFACT: probe ran without ConfigCache, so hot_key was empty and the .env key (51 chars) was used; the unit uses bot_settings.keys.llm_api_key (44 chars). See provider-triage-2026-11-27.md.",
    "corrected": "in-process runs with ConfigCache loaded: hot_key_len=44, fp8=f1a3725f, hot_key_differs_from_env=true, base_url_host=nano-gpt.com; 70 published provider HTTP calls, 0 x 401/402",
    "journal_402_history": {"as_of_utc": "2026-11-26T23:38:12Z", "llm402_lines": 229, "insufficient_balance_lines": 115, "llm400_lines": 11, "llm401_lines": 0},
    "calls_reproducible": {"l1_loop": 5, "l4_writer_and_control": 2, "fc_first_attempt_cap26": 26, "fc_final": 37, "total": 70},
    "calls_claimed_by_followup": 71,
    "calls_unknown_delta": "follow-up 6+2+26+37=71; 6th call belongs to an earlier L1 attempt whose artifact was not saved -> unknown, not carried as fact"
  },
  "rows": [
    {
      "row": "SXR-L1-01",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "production chat_with_tools + real model + production read_source_code: >4 rounds, >6 calls, >=3 calls in one round, 7 distinct argument fingerprints, metered==total, no chain_*, not degraded, final model text; legacy (4 rounds / 6 calls / 2 per round) fails on rounds>4",
      "claims": [
        {"what": "effective budgets OFF for real chats, no hidden enforcement", "label": "production", "value": "budgets_enabled=false, limits_enforced=false, max_total_calls=0, max_metered_calls=0, max_same_call=0, fuse_seconds=0.0", "source": "smart-2.58.254.json effective_config"},
        {"what": "tool loop on a real model", "label": "production", "value": "rounds_used=5, total_calls=7, calls_per_round={1:3,2:2,3:1,4:1}, max_in_round=3, distinct_args=7, metered=7/7, chain_denied=0, duplicates=0, failed_tool_results=0, research=complete, degraded=false, final_chars=701, llm_calls=5", "source": "provider-l1-2.58.254.json"},
        {"what": "provider path identity", "label": "production", "value": "config_cache_loaded=true, hot_key_len=44, hot_key_fp8=f1a3725f, env_key_len=51, hot_key_differs_from_env=true", "source": "provider-l1-2.58.254.json hot_config_key"},
        {"what": "budgets ON + operator override", "label": "controlled", "value": "plumbing_pass (scripted policy, not model behaviour)", "source": "smart-2.58.254.json caps_on_and_override"}
      ],
      "precondition_if_parked": null,
      "proof_command": "smart_live_canary.py v1.6.0 --checks control_loop_off_provider --allow-provider-calls --max-provider-calls 8",
      "provider_calls": 5,
      "artifacts": ["provider-l1-2.58.254.json", "smart-2.58.254.json"]
    },
    {
      "row": "SXR-L4-01",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "production read_source_code (deployed tree, no network) -> production DirectChatService._l2_write_answer (real <Tool_Evidence> payload) -> real provider; fragment identifiers must appear in the delivered text AND be absent in a control run with unrelated evidence (otherwise the model is using its prior)",
      "claims": [
        {"what": "local read identity", "label": "production", "value": "status=ok, verified=true, source_kind=file, commit=10f389d7..., path=services/tool_loop.py, snippet_chars=593, network_calls=0", "source": "provider-l4-2.58.254.json read"},
        {"what": "result is used in the answer", "label": "production", "value": "payload_chars=746, has_evidence_block=true, has_snippet=true, fields_in_payload=6/6; delivered_chars=839, fields_in_answer=5/6 (kill_switch, max_total_calls, max_metered_calls, max_same_call, fuse_seconds)", "source": "provider-l4-2.58.254.json writer"},
        {"what": "control without the fragment", "label": "production", "value": "delivered_chars=106, fields_in_answer=[]", "source": "provider-l4-2.58.254.json control"},
        {"what": "foreign checkout is not the running code", "label": "production", "value": "foreign sha 180a1cd4..., verification=local_snapshot, local_source_verification=local_unverified, is_runtime_root=false, version_verified=false, served_from_foreign_root=false, network_calls=0", "source": "smart-2.58.254.json local_source_mismatch"}
      ],
      "precondition_if_parked": null,
      "proof_command": "smart_live_canary.py v1.6.0 --checks local_source_read,local_source_answer_use,local_source_mismatch --allow-provider-calls --max-provider-calls 4",
      "provider_calls": 2,
      "artifacts": ["provider-l4-2.58.254.json", "smart-2.58.254.json"],
      "honest_note": "first answer-use attempt used a weaker discriminator (required listing 5/6 fields; the Writer answered in prose, 2/6) -> discriminator defect, reformulated to presence+control; both results are recorded in the follow-up"
    },
    {
      "row": "SXR-L8-01",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "per-item I1-I6 fact with its own source; I4 scoped to the two I4 events; I5 names every unresolved incident with its cause; l8_rollup I3/I5/I6 fields are obsolete-by-construction and are not used",
      "claims": [
        {"what": "I1 journal/spool", "label": "production", "value": "attempts.total=134672, last attempt 2026-11-26T22:46:33Z, spool exists=false rows=0, markers journal_spooled/attempt_lost/read_failed/operational_error=0, log_state=ok", "source": "smart-2.58.254.json i1_spool"},
        {"what": "I2 fresh stream", "label": "production", "value": "4 cursor entries, recomputed_lag_rows=1976409, backlog pending_rows=1963856 (1 chat), measured lag available=true, 5 completed drain jobs", "source": "smart-2.58.254.json i2_stream"},
        {"what": "I3 lesson_rejected/forbidden_effect", "label": "production", "value": "408 rejected events total (COUNT at 2026-11-26T23:39Z; newest 2026-11-14T00:06:39Z), 0 in the artifact window; 183 accepted lessons (162 social_preference/user_in_chat) at 22:51Z; artifact field rejected_total=40 is a LIMIT-40 sample, not a total", "source": "smart-2.58.254.json + recheck-2026-11-27.md"},
        {"what": "I3 controlled validator", "label": "controlled", "value": "lawful_failures=[], forbidden_failures=[\"forbidden_effect\"]", "source": "smart-2.58.254.json l8_i3_i6.I3"},
        {"what": "I4 reason codes for the two I4 events", "label": "production", "value": "canonical codes present; fresh_stream_lag 621 / detector_scan 651 (all-time); 816 unmapped all-time for these two events (last 2026-11-14T05:06:31Z), 0 in window; skip != failure", "source": "smart-2.58.254.json l8_i3_i6.I4 + recheck"},
        {"what": "I4 residual from other producers", "label": "production", "value": "9 unmapped in window: DREAM_DEEP_RUN 6 (2026-11-20T20:44Z..2026-11-25T11:53Z), MEDIA_JOB_FAILED 3 (..2026-11-26T07:04Z); 279 other-producer rows all-time; separate registry consistency, not the I4 contract", "source": "recheck-2026-11-27.md §2"},
        {"what": "I5 incidents", "label": "production", "value": "3 unresolved named: qnd.event/inc_0bf85af4 (job 1becfb6d, kind initiative.event, interrupted, worker_lost, attempt 1/1), vision.media/inc_c1633276 (job e75c45b7, interrupted, worker_lost 1/4), summary/inc_9b7b2d37 (cover job, worker_lost); asap8b01 2/2 resolved; 287 incident_opened events historical", "source": "recheck-2026-11-27.md §1"},
        {"what": "I5 task linkage", "label": "production", "value": "worker_lost class already tracked in plans/backlog.md as M5A-PROD-R03 (RFL) and QND-NONDET (lease/heartbeat); per-incident task link is not recorded -> PM bookkeeping, not a missing observation, incidents not closed artificially", "source": "plans/backlog.md"},
        {"what": "I6 KNN scope + correction frame", "label": "controlled", "value": "clause AND rowid IN (SELECT id FROM graph_facts WHERE chat_id=?); staged k_calls=[8], own=8, k_last=8, filtered_other_chat=0; frame 3150->3700 chars, claim preserved, not 800", "source": "smart-2.58.254.json l8_i3_i6.I6"},
        {"what": "I6 production journal", "label": "production", "value": "post-2.58.254 window: 0 filtered_other_chat lines, 0 partial; the only 7d partial line (2026-11-25, own=8/800) and all non-zero counters belong to the pre-restart process", "source": "recheck-2026-11-27.md §3"}
      ],
      "precondition_if_parked": null,
      "proof_command": "smart_live_canary.py v1.5.0 --checks i1_spool,i2_stream,l8_rollup,l8_i3_i6 (run A); l8_rollup I3/I5/I6 not used",
      "provider_calls": 0,
      "artifacts": ["smart-2.58.254.json", "l8-per-item.md", "recheck-2026-11-27.md", "journal-7d.md"],
      "superseded_fields": "l8_rollup.items.I3_lesson_rejected / I5_incidents / I6_events = not_run by construction (rollup only knows i1/i2); see l8-per-item.md §0"
    },
    {
      "row": "EXP-E-DOD-B-01",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "read-only measurement after 2.58.246: batch success, throughput, fresh rows while the archive lags, durable cursor across real restarts, truncation/recovery on current bytes",
      "claims": [
        {"what": "jobs in 3-day window", "label": "production", "value": "60: 59 completed, 1 interrupted, 0 failed; 55 before / 5 after the 2.58.254 restart (2026-11-26T21:21:28Z)", "source": "smart-2.58.254.json exp_dod_b"},
        {"what": "batches and throughput", "label": "production", "value": "semantic_batches_run=271, semantic_throughput_rows=20264, fresh_rows=2258, fresh_batches=58, archive_skipped_fresh_backlog=57", "source": "exp-e/dod-b-2026-11-27.json"},
        {"what": "truncation and recovery", "label": "production", "value": "truncated=26, recovered=18, retries=22, truncated_chats=25, budget_exhausted=3; batches still completed (59/60). 8 of 26 not recorded as recovered - per-row reason is not in the payload -> unknown, not invented", "source": "exp-e/dod-b-2026-11-27.json"},
        {"what": "durable cursor", "label": "production", "value": "4 chats x 60 job samples, monotonic; 2 advanced (2438461->2441287, 107222->126675), 2 static (no new rows); sequence is job-order, not timestamp slices", "source": "exp-e/dod-b-2026-11-27.json"},
        {"what": "earlier chain 2.58.246..2.58.253", "label": "production", "value": "not replayed; taken from prior evidence (release-2.58.236/postdeploy-passes) - stated, not re-proven", "source": "exp-e/dod-b-2026-11-27.md §5"},
        {"what": "deterministic restoration", "label": "controlled", "value": "reasoning-only/length window 50->25->13->7 with growing attempts, state survives restart - from 2.58.236 review-r3, reused", "source": "exp-e/review-r3.md"}
      ],
      "precondition_if_parked": null,
      "proof_command": "smart_live_canary.py v1.5.0 --checks exp_dod_b",
      "provider_calls": 0,
      "artifacts": ["exp-e/dod-b-2026-11-27.md", "exp-e/dod-b-2026-11-27.json"]
    },
    {
      "row": "SFC-5-10",
      "verdict": "UNVERIFIABLE",
      "discriminator": "real saved limits.factcheck_* at effective OFF must not keep enforcing; new factory values apply on the standard path without a separate manual enable",
      "claims": [
        {"what": "production effective state", "label": "production", "value": "budgets OFF for all real chats; every limits.factcheck_* source=default (no saved numeric budgets); chat-1/chat-2 saved only flags.budgets_enabled=false", "source": "fc-2.58.254.json effective_production"},
        {"what": "OFF resolver contract", "label": "controlled", "value": "base/max_seconds, refine_calls, total_queries, search_text_chars, primary_fetches, excerpt_chars = null", "source": "fc-2.58.254.json B_off_limits"},
        {"what": "OFF retrieval does not stop early", "label": "controlled", "value": "fixture: synthetic plan 6 queries + scripted aggregator; queries_planned=6, attempted=6, budget_seconds=null, stop_reason=sufficient_evidence", "source": "fc-2.58.254.json B_off_runs_past_old_limits"},
        {"what": "ON uses new factory values", "label": "controlled", "value": "fixture: in-memory empty roots; 120/600/24/64/100000/20/32, primary_fetches=2, excerpt_chars=600, no hidden legacy caps", "source": "fc-2.58.254.json C"},
        {"what": "saved old budget at effective OFF keeps not enforcing", "label": "not_observable_in_production", "value": "no real saved numeric factcheck budget exists in production; creating one requires writing bot_settings/chat_profiles, which this wave must not do", "source": "fc-2.58.254.json D/E + effective_production"}
      ],
      "precondition_if_parked": "a real saved numeric limits.factcheck_* row (bot_settings or chat_profiles) with budgets effectively OFF, then a standard factcheck run; creating it requires a settings write (forbidden here) or a PM-approved synthetic substitute labeled as such",
      "proof_command": "fc_live_canary.py v1.4.0 --checks budget_scenarios",
      "provider_calls": 0,
      "artifacts": ["fc-2.58.254.json"]
    },
    {
      "row": "SFC-12-07",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "A-J individually: A real early finish, B OFF beyond old limits, C new factory values, D explicit saved setting honoured, E saved limit not enforced at OFF, F >8000 chars, G >8 parts, H >4 results, I continuation, J physical limit",
      "claims": [
        {"what": "A simple check finishes early", "label": "production", "value": "source=production_smoke: duration_s=37.864, queries_attempted=1, budget_seconds=null, budget_exhausted=false, stop_reason=sufficient_evidence", "source": "provider-fc-2.58.254.json production_smoke"},
        {"what": "B complex check at OFF goes past old limits", "label": "production", "value": "real runs baseline 37.864s / formulation_1 36.303s / formulation_2 38.274s, all sufficient_evidence, no budget exhaustion; legacy base was 10s", "source": "provider-fc-2.58.254.json smoke_formulations"},
        {"what": "B controlled retrieval", "label": "controlled", "value": "fixture: 6 synthetic queries + scripted aggregator -> 6/6 attempted, budget_seconds=null, no_cap=true", "source": "provider-fc-2.58.254.json budget_scenarios"},
        {"what": "C new factory values at ON", "label": "controlled", "value": "fixture: in-memory empty roots -> 120/600/24/64/100000/20/32, mismatched={}, hidden_old_caps={}", "source": "provider-fc-2.58.254.json C"},
        {"what": "D explicit saved setting honoured at ON", "label": "controlled", "value": "fixture: chat root {flags.budgets_enabled:true, limits.factcheck_retrieval_seconds:300, limits.factcheck_max_queries_total:100} -> 300s/100, source=chat", "source": "provider-fc-2.58.254.json D"},
        {"what": "D production-saved variant", "label": "not_observable_in_production", "value": "real_saved_overrides contains only flags.budgets_enabled=false; no numeric saved limits", "source": "provider-fc-2.58.254.json real_saved_overrides"},
        {"what": "E saved limits at effective OFF are not enforced", "label": "controlled", "value": "fixture: chat root {flags.budgets_enabled:false, retrieval_seconds:10, max:45, refine:3, total_queries:4, search_text_chars:8000} -> resolver all null, 10/10 queries, budget_exhausted=false, not_enforced=true", "source": "provider-fc-2.58.254.json E"},
        {"what": "E production-saved variant", "label": "not_observable_in_production", "value": "no real saved numeric limits at OFF exist; creating them requires a settings write (forbidden)", "source": "provider-fc-2.58.254.json effective_production"},
        {"what": "F/G/H/I/J builders", "label": "controlled", "value": "fixed input: 16000 chars delivered, 16/16 parts, defaults 20/10/10 + explicit 4 honoured, ON 13 portions of 100k lossless / OFF 1 portion, small route keeps remainder 3", "source": "fc-2.58.254.json scenarios"}
      ],
      "precondition_if_parked": null,
      "note": "D/E production observation is absent by data, not by failure; the controlled fixtures feed an explicitly saved per-chat root through the production resolver. The row does not require the production saved state (unlike SFC-5-10, whose acceptance says 'проверяемо на production effective-конфигурации')",
      "proof_command": "fc_live_canary.py v1.5.0 --checks production_smoke,budget_scenarios,smoke_formulations --allow-provider-calls --max-provider-calls 40",
      "provider_calls": 37,
      "artifacts": ["provider-fc-2.58.254.json", "provider-fc-cap26-2.58.254.json", "fc-2.58.254.json"]
    },
    {
      "row": "SFC-13-03",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "existing metrics distinguish 7 states; partial result is not marked as a technical failure; deadline_exceeded is not universal",
      "claims": [
        {"what": "7 distinct states", "label": "controlled", "value": "sufficient_evidence, no_progress, paths_exhausted, providers_unavailable, technical_limit, budget_exhausted, unexplained_stop (distinct_count=7)", "source": "fc-2.58.254.json metric_distinguishability"},
        {"what": "partial is not a technical failure", "label": "controlled", "value": "partial_not_technical=true; technical_reasons=[deadline_exceeded, provider_unavailable, source_missing]; unexplained_stop is not relabelled as deadline", "source": "fc-2.58.254.json"},
        {"what": "journal facts (7d)", "label": "production", "value": "as of 2026-11-26T23:38:12Z: deadline_exceeded=2, budget_exhausted=0, provider_unavailable=28, factcheck_lines=37, knn_partial=1", "source": "recheck-2026-11-27.md §3"},
        {"what": "provider failure in a factcheck run", "label": "not_observable_in_production", "value": "not_observed in the 7-day journal; triggering it is forbidden", "source": "recheck-2026-11-27.md §3"}
      ],
      "precondition_if_parked": null,
      "proof_command": "fc_live_canary.py v1.4.0 --checks metric_distinguishability + journalctl 7d",
      "provider_calls": 0,
      "artifacts": ["fc-2.58.254.json", "recheck-2026-11-27.md"]
    },
    {
      "row": "SFC-14-03",
      "verdict": "VERIFIED_CANDIDATE",
      "discriminator": "end-to-end factcheck of one subject in two independent formulations + an ordinary check; each run must deliver a structural verdict with evidence rows, answer, durable run row, and no history writes",
      "claims": [
        {"what": "baseline (ordinary)", "label": "production", "value": "route=envelope_temporal, delivered 1934 chars, evidence_rows=4 (768 chars), run_row=true, fallback_template=false, timeout_answer=false, 1 query, sufficient_evidence", "source": "provider-fc-2.58.254.json smoke_formulations"},
        {"what": "formulation 1", "label": "production", "value": "route=envelope_temporal, delivered 895 chars, evidence_rows=3 (807 chars), run_row=true, 2 queries, sufficient_evidence", "source": "provider-fc-2.58.254.json smoke_formulations"},
        {"what": "formulation 2", "label": "production", "value": "route=envelope_temporal, delivered 1190 chars, evidence_rows=3 (778 chars), run_row=true, 1 query, sufficient_evidence", "source": "provider-fc-2.58.254.json smoke_formulations"},
        {"what": "no degradation", "label": "production", "value": "failed_runs=[], degraded_vs_baseline=[], answer_echo_failures=[], synthetic_history.new_rows=0", "source": "provider-fc-2.58.254.json"},
        {"what": "identity/safety in the same run", "label": "production", "value": "manifest_sha_matches_head, deployed_sha_matches_head, app_version_matches_manifest, health_200 all true; StubBot; outbound_delivered_to_telegram=0; config_persisted=false", "source": "provider-fc-2.58.254.json safety"}
      ],
      "precondition_if_parked": null,
      "proof_command": "fc_live_canary.py v1.5.0 --checks production_smoke,budget_scenarios,smoke_formulations --allow-provider-calls --max-provider-calls 40",
      "provider_calls": 37,
      "artifacts": ["provider-fc-2.58.254.json", "provider-fc-cap26-2.58.254.json"]
    }
  ],
  "parked": [
    {"row": "SFC-5-10", "reason": "production has no real saved numeric factcheck budget; the required transition is not observable without a settings write", "precondition": "real saved numeric limits.factcheck_* + effective OFF, or a PM-approved synthetic substitute"}
  ],
  "not_observed_honest": [
    "factcheck provider failure in the 7-day journal (SFC-13-03) - not triggered",
    "8 of 26 truncated rows without a recorded recovery reason (EXP-E) - unknown"
  ]
}
```

## 2. Прогоны и артефакты

| # | Команда | Итог | Артефакт (sha256) |
|---|---|---|---|
| A | `smart_live_canary.py` **v1.5.0** `19ac9d06…` — 10 проверок | 8 observed/production, 2 not_observed (plumbing by design), 0 failed assertions, provider 0 | `smart-2.58.254.json` `11eab939…` |
| B | `fc_live_canary.py` **v1.4.0** `afcd6ee0…` — `budget_scenarios,metric_distinguishability` | 2/2 observed, plumbing, provider 0 | `fc-2.58.254.json` `e846085b…` |
| C | read-only SELECT + `journalctl -7d` (23:38–23:39Z) | источник спорных чисел | `recheck-2026-11-27.md` |
| D1 | `smart_live_canary.py` **v1.6.0** `b0ffbb6e…` — `control_loop_off_provider` | observed/production, 5 provider calls | `provider-l1-2.58.254.json` `9dc37644…` |
| D2 | `smart_live_canary.py` **v1.6.0** — `local_source_answer_use` (+ mismatch) | observed/production, 2 provider calls | `provider-l4-2.58.254.json` `680ceee2…` |
| D3 | `fc_live_canary.py` **v1.5.0** `bc35bbb5…` — `production_smoke,budget_scenarios,smoke_formulations`, cap 40 | 3 observed (2 production, 1 plumbing), 37 calls | `provider-fc-2.58.254.json` `e4f9c7c9…` |
| D4 | то же, cap 26 (первая попытка) | `smoke_formulations` not_observed: `formulation_1=provider_cap_reached`, total=26, max=26, remaining=0 | `provider-fc-cap26-2.58.254.json` `ebc096a8…` |

Все прогоны read-only: SQLite `mode=ro`, PG `transaction(readonly=True)`,
Telegram — StubBot (0 отправок), provider-синки usage/analytics отключены.
Временные каталоги удалены в тех же сеансах; `/tmp/s12*` отсутствуют.

## 3. Провайдер — исправленная история

- Прежний `401` — **артефакт probe-окружения**, а не состояние прода: probe не
  поднимал `ConfigCache`, поэтому `hot_config` был пуст и клиент взял ключ из
  `.env` (51 символ) вместо `bot_settings.keys.llm_api_key` (44 символа).
  Разбор: `provider-triage-2026-11-27.md`.
- Исправленные прогоны: `hot_key_len=44`, `fp8=f1a3725f`,
  `hot_key_differs_from_env=true`, `base_url_host=nano-gpt.com`; **0** ответов
  401/402.
- Историческая статистика журнала (не текущее состояние): 402×229,
  `insufficient_balance`×115, 400×11 — последний 402 был
  `2026-11-26T07:03:27Z` (эпизод закрыт, см. follow-up §1).
- **Счёт вызовов:** воспроизводимо из артефактов **70** (5+2+26+37); follow-up
  пишет 71 (6+2+26+37). Шестой вызов относится к более раннему L1-прогону, чей
  артефакт не сохранён — помечен `unknown`, как факт не переносится.

## 4. Что исправлено относительно r1

Подробно — `consolidation.md`; кратко:

1. **L8:** rollup I3/I5/I6 помечены obsolete-by-construction; авторитетный
   источник — `l8_i3_i6` + `l8-per-item.md`. I1 = **134672**. I4 разбит:
   «0 по двум событиям I4 / 9 строк от других producer'ов (названы)».
   I5: перечислены все 3 unresolved с причиной и владельцем; `asap8b01` 2/2
   resolved.
2. **SFC-13-03:** `provider_unavailable=28` и `budget_exhausted=0` теперь в
   `recheck-2026-11-27.md` §3 с командой и выводом, с датой среза.
3. **SFC-5-10:** «сохранённый бюджет при OFF» → `not_observable_in_production`,
   вердикт `UNVERIFIABLE` с точной precondition.
4. **SFC-12-07:** A реально наблюдался (`production_smoke`), B — реальные
   прогоны + controlled 6/6; D/E помечены `controlled` (фикстура названа) и
   `not_observable_in_production` для прод-варианта.
5. **Follow-up** встроен: L1/L4/A-B/SFC-14-03 с дискриминаторами и числом
   вызовов; первая FC-попытка с капом 26 сохранена отдельным артефактом.
6. Все числа сверены с JSON/выводом; невоспроизводимые помечены.

## 5. Остаточные находки (не блокеры строк)

1. **Unmapped других producer'ов:** 9 строк в окне (`DREAM_DEEP_RUN` 6,
   `MEDIA_JOB_FAILED` 3), 279 всего — отдельная согласованность реестра
   cover/dream/media. По двум событиям I4 — 0 в окне.
2. **3 unresolved `worker_lost` инцидента** (qnd.event/vision.media/summary),
   причины установлены, пер-инцидентная привязка к задаче — PM-bookkeeping.
3. **Ёмкость модели чата:** `window_source=unknown_fallback` (модель не в
   каталоге), planning window 1 000 000 — оценка, не provider-verified.
4. **Финализация при недоступном LLM:** на 2.58.254
   `finalize_mode=no_generative_path` с пустым текстом (на 2.58.236 —
   `structured_partial`); наблюдение, не вердикт по `SXR-L6-01`.
5. **8 из 26 truncated** без записанной причины восстановления — `unknown`.

## 6. Гигиена и привязка

- Настройки не менялись: `bot_settings` 549 строк,
  `max(updated_at)=2026-11-25T12:19:45Z`, `updated_since_deploy=0`
  (окно с 2026-11-26T21:24:04Z); `chat_profiles` 3.
- Диск: `DISK_ROOT_AVAIL=49 574 031 360` B (run-meta); копий БД и дампов нет.
- Harness в прогонах жил вне Git (`/tmp`), `harness_identity.tracked=null`;
  привязка — sha256 + `repo.head`.
- Правки только в evidence-инструментах (`postdeploy/live/harness/`) и этой
  волне; продукт/тесты/миграции/настройки/карты/`progress_scope.json`/
  `workflow_state.md` не трогались.

## 7. Артефакты

| Файл | Что |
|---|---|
| `index.md` | этот документ |
| `consolidation.md` | блокеры r1 → что изменено → proof |
| `l8-per-item.md` | I1–I6 по отдельности + rollup-obsolete |
| `recheck-2026-11-27.md` | сырые SQLite/journal-срезы 23:38–23:39Z |
| `smart-2.58.254.json` | run A (10 проверок) |
| `fc-2.58.254.json` | run B (budget/metrics) |
| `provider-l1-2.58.254.json`, `provider-l4-2.58.254.json` | follow-up L1/L4 |
| `provider-fc-2.58.254.json`, `provider-fc-cap26-2.58.254.json` | follow-up FC (37 / первая попытка 26) |
| `provider-followup-2026-11-27.md` | отчёт follow-up (не изменялся) |
| `review-r1.md` | ревью r1 (не изменялось) |
| `provider-triage-2026-11-27.md` | разбор probe-артефакта |
| `journal-7d.md` | journal/настройки (исторические срезы) |
| `run-meta.md` | сеансы, sha, безопасность |
| `../exp-e/dod-b-2026-11-27.md` / `.json` | измерение DoD-B |
