# Changed files summary (base `4e3eee74f` → product candidate `ca37352bb`)

42 файла вне `evidence/**` (`checks/changed-files.txt`):

- **Runtime services — 24:** `shop_store.py`, `shop_vote_lifecycle.py`,
  `shop_votes.py`, `shop_moderation_intent.py`, `shop_orders.py`,
  `shop_execution.py`, `shop_context.py`, `managed_directives.py` (P0AB);
  `provider_routing.py` (new, P0C), `llm_client.py`, `llm_probe.py`,
  `model_slots.py`, `embedding_control_plane.py`, `direct_l1.py`,
  `summary_llm_supervisor.py`, `summary_memory.py`, `pipeline_events.py`,
  `status_service.py` (P0C); `direct_chat_service.py`,
  `response_freshness.py`, `smart_cache.py` (P0D); `mca_experience_jobs.py`
  (P0C+P0E combined), `mca_vision.py`, `experience_diagnostics.py` (P0E).
- **Root/bot — 1:** `bot.py` (P0C startup route validation).
- **Handlers/Web — 2:** `handlers/shop_votes.py` (P0AB),
  `web/api/memory_overview.py` (P0E).
- **Config/version/docs — 5:** `config/settings.py`, `README.md`,
  `CHANGELOG.md`, `plans/docs/param-registry-round1025.meta.md`,
  `docs/prompt-versioning-contract.md`.
- **Tests — 10:** новые `tests/test_p0ab_durable_moderation_recovery.py`,
  `tests/test_p0ab_reconcile_performance.py`,
  `tests/test_p0c_provider_routing_recovery.py`,
  `tests/test_p0d_reply_duplication_quality.py`,
  `tests/test_p0e_experience_vision_01.py`; изменённые
  `tests/test_shop_durable.py`, `tests/test_direct_chat.py`,
  `tests/test_rlr_no_second_author.py`, `tests/test_exp_e_trunc_lag_amendment.py`,
  `tests/test_evol018_prompt_audit.py`.
- **Evidence, включённое merge-коммитами:** `evidence/p0ab-durable-moderation-reconciliation-01/**`,
  `evidence/p0c-provider-routing-recovery-01/**`,
  `evidence/p0d-reply-duplication-quality-01/**`,
  `evidence/p0d-reply-duplication-quality-visual/**`,
  `evidence/p0e-experience-vision-01/**`,
  `evidence/p0a-vote-preflight-2026-12-16/**`; плюс этот каталог
  `evidence/p0-release-integration-01/**` (evidence-коммит).

AGENTS.md, `services/database.py`, `services/prompt_registry.py`,
workflow DB не изменялись.
