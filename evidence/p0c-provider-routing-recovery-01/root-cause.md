# P0C-PROVIDER-ROUTING-RECOVERY-01 — root cause and fix

Base: `4e3eee74f12f699126854d752602b107262f3a1d` (2.58.350 + owner docs).
Production deployed code observed read-only: `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d` (2.58.350 release evidence).

## Actual effective route findings (production, sanitized)

* PG `models.llm_base_url` = `https://nano-gpt.com/api/v1`, model `deepseek/deepseek-v4.1-flash-1017-uncensored` (NanoGPT). Same NanoGPT key is used for `keys.llm_api_key` and `keys.embedding_api_key`.
* PG `models.llm_fallback_base_url` = `https://apinet.cloud/v1`, model `deepseek-v4.1-flash`, key configured. This PG value overrides env `LLM_FALLBACK_BASE_URL=https://api.deepseek.com` because `hot.get` prefers PG.
* `models.service_primary_base_url` = `https://openrouter.ai/api/v1`, model `nvidia/nemotron-3-ultra-550b-a55b:free` (credentials same as OpenRouter key).
* `models.text_task_routes` assigns `direct.l1`, `factcheck.analysis`, `search.rerank`, `summary.l1` to `answers.primary` (NanoGPT). Writer (`direct.writer`) inherits `answers`.
* Effective old chains before fix:
  * `answers` = NanoGPT primary -> APINet reserve (from legacy `models.llm_fallback_*`) -> ordinary Writer fallback also called APINet `/chat/completions`.
  * `service` = OpenRouter free primary -> NanoGPT -> APINet reserve.
* Semantic batch uses role `service` (`mca.experience`): in the 20:29 incident it tried OpenRouter 429 (retried), then NanoGPT 402, then APINet 403 `insufficient_user_quota`; repeated per batch with no shared circuit. At 20:50 old runtime even received HTTP 200 from APINet chat when NanoGPT was still out of balance.
* Embeddings: PG `models.embedding_base_url` = `https://api.nano-gpt.com/api/v1` (NanoGPT), `models.embedding_model_name` = `gemini-embedding-001`, `models.embedding_dim` = 3072; fallback1/2 = Google `generativelanguage.googleapis.com/v1beta/openai` with separate keys and same model. Env `EMBEDDING_BASE_URL` still carries `https://apinet.cloud/v1` (stale default), which is also evidence that APINet belongs to the embedding provider role. Embedding identity/dimension machinery (`resolve_index_compat` / MSI / canary / generations) untouched; no mass reindex.

## Root causes fixed

1. **No endpoint capability validation**: an endpoint configured as embeddings was accepted as a chat/fallback/reserve leg just because old `models.llm_fallback_*` pointed at it. Fixed by purpose-derived endpoint capabilities in `services/provider_routing.py` (no host/model hardcoding): endpoints configured in embedding slots and not explicitly configured as primary/role/task/connection chat slots are rejected for chat (`embedding_only_endpoint`, category `unsupported_capability`). Explicit primary chat endpoints remain dual-use. Applied in `model_slots` (answers/service chains, task/connection catalog, legacy task profiles), `llm_client` (role chains, legacy fallback, `_post` guard incl. direct L1 bridge), `llm_probe`, and startup validation log. Runtime re-reads hot config each call, so config fixes apply without restart; no owner settings overwritten.
2. **Auth/quota/balance conflation**: all 401/402/403 were generic `LLMAuthError` (403 quota was logged as `LLM auth failed (403)`). Added typed `LLMBalanceError` (402/`insufficient_balance`), `LLMQuotaError` (403 structured quota e.g. `insufficient_user_quota`), real `LLMAuthError`, `LLMUnsupportedCapabilityError`, `LLMCircuitOpenError`, `LLMBackgroundDeferredError`; metadata `error_category`/`error_code`/`retry_after_seconds`/`circuit_open`. Embedding control plane treats quota/balance as quota-parked group with existing bounded P2 probe recovery (not `auth_failed`), preserving independent Google fallback.
3. **No shared route/account circuit or coordinated retry**: added per-client `RouteCircuitRegistry` in `services/provider_routing.py` shared by all roles/callers of the LLM client:
   * model/route key (`purpose|route|endpoint|model|credential_fp`) isolates one overloaded model from other models of the same provider;
   * account/credential key (`purpose|account|endpoint||credential_fp`) for 402/403 balance/quota/auth shared across models;
   * 429 respects Retry-After at circuit level (including HTTP-date), transient 5xx/timeouts/transport open route circuit with backoff+jitter, retry observer opens circuit during retry windows so concurrent/sequential roles fail fast;
   * half-open single probe after cooldown recovers automatically without restart/manual clear; new credential fingerprint bypasses old credential circuit;
   * interactive priority: background calls defer while interactive calls are active and do not consume half-open probes during interactive activity.
4. **Semantic batch durable retry/loop**: provider unavailable now records durable per-chat/fresh retry reason (`llm:<category>`), attempts and next attempt (`retry_at` from provider/circuit hint capped by existing semantic backoff), leaves cursors/pending intact; a fresh batch outage stops further tail calls in the same pass (no fresh+tail double storm); hard-coded 90s local `wait_for` cap removed in favour of existing LLM transport policy; batch checkpoint behavior preserved.
5. **Output budget inspection**: semantic 32-row batch budget 4608 = 512 contract + 48*32 candidates (2048) + 25% margin (512) + 2048 reasoning reserve; reasoning reserve is dropped only when capability proves `supports_reasoning=False`; no silent trim introduced. Background `memory.facts` call omitted max_tokens and NanoGPT estimated model max 65536 (required $0.087 at 20:49:58) — recorded as contract observation; no silent quality cap added.

## Residual gaps / notes

* No production deploy/restart/config write was performed in this Builder task; comparison evidence is sanitized read-only production logs/config and local candidate tests.
* Existing base test suite has known baseline failures unrelated to this change (confirmed on a clean archive of base commit): `test_p0_llm_transport_258206` 2 docs/admin tests, `test_direct_fallback_recompose_asap32` 5 tests monkeypatching narrow fallback signatures, `test_chat_keys::test_parallel_generate_usage_attributed_per_chat`, `test_p0_embed_503_failover` 3 tests (`FactsRecordingLLM.generate` lacks `role` kwarg), `test_p0_l1_model_switch` 2 tests, `test_webapp_round1012_ui::TestCatalogDelta1012::test_counts`.
* Direct ambient failure phrase `CHAT_ERROR_PHRASES` is existing direct-chat UX (not changed here) — P0-C guarantees no false success/stale answer in provider routes/background; duplicate-phrase UX is P0-D scope.
