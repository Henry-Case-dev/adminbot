# P0C-PROVIDER-ROUTING-RECOVERY-01 — root cause and fix

Base: `4e3eee74f12f699126854d752602b107262f3a1d` (2.58.350 + owner docs).
Initial P0-C candidate: `a34eefb9c471cad2130b36b3d96d3a2f9716cbe1`.
Reviewer follow-up 1 candidate code commit: `f6f885ac7530232268e97eddcff7037b5a1b7f10`.
Reviewer follow-up 2 (status/health F1) candidate code commit: `5cba24c79104959e22ee6c0572eb35c30c82172e`; fixes APINet chat probes from `/api/status`.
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


## Independent Reviewer follow-up fixes (F1/F2/F3)

### F1 — closed remaining APINet chat-completions bypasses
* `LLMClient._post_fallback` now applies the same configured-purpose chat capability guard (`_chat_capability_denied`) before HTTP and rejects embedding-only endpoints with typed `LLMUnsupportedCapabilityError` (no network), also for explicit `base_url` override. It additionally guards direct calls with its own shared circuit lease when no outer lease is supplied.
* `LLMClient.stream_chat_completion` now validates chat capability before opening SSE and rejects embedding-only endpoints with zero HTTP; successful/error paths use the shared circuit lease.
* `summary_llm_supervisor._fallback_attempt` validates fallback profile/base endpoint capability before capacity/network; `execute_supervised` resolves legacy fallback via capability-aware `_legacy_fallback_available` (checks `llm._fallback_chat_allowed` and configured purpose) so legacy inherited `LLM_FALLBACK_*` to embeddings-only APINet is skipped with category `unsupported_capability`, preserving explicit primary dual-use.
* Explicit primary/role/task/connection chat slots remain dual-use by configured purpose; no host/model hardcoding.

### F2 — shared taxonomy/circuit on summary fallback, streaming, probe
* Shared `provider_status_error()` / `LLMClient._provider_status_error()` classifies HTTP statuses identically everywhere: 402/`insufficient_balance` → `LLMBalanceError`, 403 structured `insufficient_user_quota`/quota → `LLMQuotaError` (never auth), real 401/403 → `LLMAuthError`, 429 with Retry-After (numeric/HTTP-date) → `LLMRateLimitError`, 5xx → `LLMServerError`, 400/404 config/unsupported/bad-request with status/code/category; attaches `status`, `body`, `headers`, `retry_after_seconds`, `error_code`, `provider_account_wide`.
* `summary_llm_supervisor._fallback_attempt` uses the shared helper instead of manual status branches; opens the shared route/account circuit lease across its bounded 1+1 fallback loop (so first transport failure still gets its one retry, but other roles fail fast), records final status/circuit failure, and clones cached circuit errors without mutating the stored exception. Legacy fallback denial and circuit skip log category/reason.
* `stream_chat_completion` uses shared taxonomy and circuit with success/failure transitions.
* `llm_probe.probe_openai` now returns `error_category` (+ `error_code`, `retry_after_seconds` for 429/5xx) while preserving existing `status="error"` compatibility; `probe_block` propagates these fields and capability denial category/code.

### F3 — cancelled half-open probe no longer wedges circuit
* `RouteLease.release()` now calls `RouteCircuitRegistry._on_release`: claimed HALF_OPEN probe cells have `probe_in_flight` cleared and return to OPEN with an expired `next_retry_at`, so the next single request can probe/recover while duplicate concurrent probes remain blocked. Normal `success()` closes cells and `failure()` reopens with new cooldown remain unchanged.
* LLMClient cancellation/BaseException and fallback/supervisor finally paths release leases; regression tests cover cancelled probe through `LLMClient` and direct registry, plus no duplicate probe.

### Nonblocking — semantic durable row_limit
* `_defer_semantic_chat` preserves an existing durable reduced `row_limit` when deferring for provider outage before the truncated chat retries; regression test added.

### Additional compatibility
* `_fallback_with_retries` omits `sent` kwarg for test/legacy stubs when `sent is None` and uses safe `getattr` for capability checks, preserving legacy diagnostics tests (`test_hotfix_round1025_logging`).
* Transport status handling uses `_response_body_text` so minimal response doubles without `.text` remain compatible.


## Reviewer follow-up 2 — status/health chat probe F1

* Centralized configured-purpose chat capability guard inside `llm_probe.probe_openai(kind="chat")` (shared helper `_chat_capability_denial`): an embedding-only endpoint returns `ok=False, status="unsupported_capability", error_category="unsupported_capability", error_code=reason, capability_reason=reason` with **zero HTTP** before any `/chat/completions` call. `probe_block` delegates to this central guard (no duplicate path).
* `status_service.llm_registry` marks legacy `llm_fallback_*` capability truthfully (`chat_capable`, `capability_denied=true`, `capability_reason`); `_build_llm_card` returns denied/unsupported health without calling network for denied fallback and exposes card fields `chat_capable=false`, `capability_denied=true`, `capability_reason`.
* `_ping_provider` propagates `error_category`, `error_code`, `retry_after_seconds`, `capability_reason` into health/card responses so quota vs auth vs capability denial are distinguishable.
* Existing chat probes still work (`llm_main` in snapshot); embeddings probe to the same endpoint remains allowed for its configured purpose. Regression test asserts `/api/status` snapshot and direct probe paths never send `/chat/completions` to the embedding-only fallback.
