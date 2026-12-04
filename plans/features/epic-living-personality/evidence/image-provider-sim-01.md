# IMG-SIM-01 — isolated external image provider simulator

- **Date:** 2026-12-05.
- **Candidate:** branch `feat/image-provider-simulator`, base `9c4caa67e`
  (2.58.308). Commit SHA is recorded in the workflow checkpoint.
- **Source of requirements:** `plans/owner_inputs/2026-12-05-image-provider-test-simulation.md`
  (owner directive, §5.1 of `AGENTS.md`).
- **Scope:** level A contract tests + simulator implementation. Level B live
  Telegram acceptance and level C paid provider check are separate.

## 1. Simulation boundary

The narrowest external seam was chosen — the provider network call itself:

| Operation | Seam | Why it is the narrowest |
|---|---|---|
| generation POST/GET | `services/image_generation.py::_http_request` | The single httpx wrapper used by `_generate_post`, `_generate_get`, `_probe_post/get` and the legacy download; product parsing/error mapping run unchanged on the simulated `httpx.Response`. |
| generation CDN download | `services/image_generation.py::_download_image_bytes` | The SafeFetcher path used when `MCA_SAFE_FETCH_ENABLED` (default ON); returns simulated bytes or a typed error, no network. |
| edit POST | `services/cover_style_edit.py::_post_json` | The single external POST of the edit adapter; `edit_image` parsing/route/capability logic runs unchanged. |
| edit CDN download | `services/cover_style_edit.py::_get_bytes` | The single external GET of the edit adapter. |
| provider discovery | `services/media_execution.py::NanoGPTImageAdapter.discover_capabilities/_discover_endpoints` | External metadata, needed so a live NanoGPT edit does not hit the network during simulation. |

`image_generation`/`image_edit` are **not** replaced: prompt assembly,
routing, tool choice, response parsing, artifacts, delivery and budgets run
their real code. The simulator only fabricates the provider response
(`httpx.Response`/bytes) or raises the requested provider failure.

## 2. Trusted context and isolation

- New module `services/image_provider_sim.py`.
- Server switch: `IMAGE_PROVIDER_SIMULATION_ENABLED` (ClassVar, **default
  OFF**), so the production route/provider is unchanged.
- Trusted context: `activate(SimulationContext(...))` (harness/tests only);
  a `contextvars` value propagates to background/child tasks. Optional
  durable marker `IMAGE_PROVIDER_SIMULATION_STATE` lets a deferred job after
  a restart recover the same scenario.
- **Fail-closed:** if the switch is ON but the context for the operation is
  missing (or belongs to the other operation), `intercept()` raises
  `SimulationContextLost`; the adapters translate it to
  `simulation_context_lost` and never construct a network client. The same
  applies to retries and the image fallback contour — there is no paid
  fallback from a simulated route.
- No user activation path: no handler/web/service outside the four provider
  seams imports the module; no tool schema exposes simulation (asserted by
  tests). Scenario is selected by the trusted context, never by the prompt.
- Synthetic pixels are marked `TEST/SIMULATED` (visible border + PNG `tEXt`
  chunk). PNG is stdlib; JPEG uses the environment's existing ffmpeg when
  present, otherwise falls back to PNG (honest capability, no new runtime
  dependency).

## 3. Supported scenarios

Success (PNG/JPEG, b64/url, arbitrary size/aspect, controllable delay),
edit with 1+ references (output size follows the real source; reference
sha256 + order recorded; coloured bands prove inputs arrived), and:
`error_402`, `error_429`, `error_500`, `error_503`,
`temporary_unavailable`, `network_break`, `timeout`, `indeterminate`,
`bad_json`, `no_image`, `bad_b64`, `corrupted_file`, `unsupported_format`,
`references_unsupported`, `empty`. Download failures are independently
controllable (`download_scenario`). Every call records a unique
`provider_call_id`, actual final prompt (in-memory test observability),
prompt sha256, model, params, reference sha256/order and metadata; an
`IMAGE_PROVIDER_SIMULATED` agentic event carries only R17-safe fields.

## 4. Tests (RED → GREEN)

- **RED on base `9c4caa67e`** (separate detached worktree, same test file):
  `ImportError: cannot import name 'image_provider_sim' from 'services'` —
  collection error, 1 error.
- **GREEN on candidate:** `tests/test_image_provider_sim.py` — **57 passed**
  (r2; the initial r1 candidate had 48; the r2 review-blocker tests are
  included).
- Existing related suites: `test_image_generation_round1023.py` (excluding
  the pre-existing repo-wide secret scan) **57 passed, 1 deselected**;
  `test_ar_c3_image_edit_capability.py`, `test_cfg02c_image_isolation.py`,
  `test_shop_image_effect.py`, `test_image_daily_limit_round1026.py`,
  `test_cfg02b_image_freq_limits.py`,
  `test_direct_execution_image_edit_derivation.py`,
  `test_shop_image_credits.py` — **185 passed**.
- Covered: success generation (b64/url, PNG/JPEG, GET mode, delay), every
  error class above, edit with 3 references and hash/order verification,
  adapter `submit_generation`/`submit_edit`, lost context (generation + edit,
  no network client constructed), wrong-operation context, durable context
  after a contextvar reset, scenario-not-from-prompt (two directions),
  production route when disabled (real `_http_request` used, simulator
  empty), no user activation path, no leak into LLM/Vision/embedding/memory/
  scheduler, and finance: reserve→commit on delivery, release on provider
  failure, paid shared budget consume/release on failure, idempotent replay
  with no provider call.

## 5. Provider availability check (§0) — no image generation

Read-only only; **0 paid generation calls**.

- `GET https://nano-gpt.com/api/v1/models` with the configured NanoGPT key →
  **HTTP 200**, 56 811 bytes JSON (free model list). Provider reachable.
- `GET https://nano-gpt.com/api/v1/image-models?detailed=true` → read
  timeout at 20 s and again at 60 s (two attempts). Endpoint did not answer;
  recorded honestly, no retry loop.
- Existing read-only evidence `image-provider-balance-01.md` (commit
  `69ab8b887`): `POST https://nano-gpt.com/api/check-balance` →
  `usd_balance = 0.00012367`, required ≈ `0.04 USD` per image → HTTP 402
  `insufficient_balance` is an external balance condition, not a code defect.
- **Cost of this check:** 0 USD (models/balance endpoints are read-only, no
  generation).

## 6. r2 — independent review `748eff9a` blockers (B1–B3)

All three blockers reproduced and fixed; RED proven on the pre-fix candidate
`728fc30`, GREEN on this candidate.

- **B1 (discovery fail-closed).** Discovery is now part of the same trusted
  boundary. With `IMAGE_PROVIDER_SIMULATION_ENABLED=true` and a
  missing/foreign context, `discovery_capabilities`/`discovery_endpoints`
  raise `SimulationContextLost` instead of falling through to a real
  `httpx.AsyncClient`. `chat_id` is threaded into
  `NanoGPTImageAdapter.discover_capabilities/_discover_endpoints`,
  `resolve_edit_route`, `resolve_capabilities_auto/verified`, and
  `maybe_media_fallback`; `submit_generation` runs under `operation_chat`.
  Tests: `IMAGE_FALLBACK_BASE_URL=https://nano-gpt.com/api/v1` fallback and
  NanoGPT edit-route discovery with a recording `httpx.AsyncClient` bomb;
  assert zero client attempts.
- **B2 (chat scope).** `SimulationContext.chat_id` is now enforced:
  `intercept(operation, chat_id)` compares it with the actual operation chat
  (explicit or `operation_chat` contextvar); missing context, unscoped
  context, or a foreign chat is `simulation_context_lost`. Generation and
  probe bind the actual chat around the provider call; edit/discovery pass it
  explicitly. Tests: context for «Тестовая» (`-1005778012842`) on
  `chat_id=123456789` fails closed for generation and edit; matching chat
  succeeds; direct `intercept` and unscoped-context cases.
- **B3 (observability).** `IMAGE_PROVIDER_SIMULATED` is registered in the
  existing closed enum (`AGENTIC_EVENT_TYPES`/`EVENT_FIELDS`) and in
  `execution_graph_source._AGENTIC_EVENT_FIELDS`; the event is now actually
  emitted and stored. Fields are R17-safe (`operation`, `scenario`,
  `provider_call_id`, `prompt_sha256`, `model`, `references`, `response_form`,
  `width`, `height`, `image_format`, `source=simulated`). Test reads the
  stored event and asserts no raw prompt/content. Existing enum-count oracle
  updated 40→41.

### r2 test results

- RED on pre-fix `728fc30` (detached worktree, same updated tests,
  `-k "TestReviewBlockers or TestObservability"`): **8 failed, 1 passed** —
  B1 fallback/route network clients, B2 foreign-chat succeeds, B3 event
  missing/type unregistered.
- GREEN on candidate (same selection): **9 passed**.
- `tests/test_image_provider_sim.py`: **57 passed**.
- 9 related suites (agentic events, image generation, AR-C3 edit,
  CFG-02C isolation, shop image effect, daily limit, freq limits, direct
  edit derivation, image credits): **294 passed, 1 deselected** (the
  pre-existing repo-wide secret scan).
- 10 media/cover suites: **213 passed**.
- Focused 5-suite run (sim, agentic events, AR-C3, direct edit,
  media execution): **160 passed**.

## 7. r3 — r2 review `8c8516d4` blocker B4 (cache isolation)

**Mechanism chosen:** do not cache fail-closed simulated discovery results.
The cache keys stay `(base_url, model)` / provider+base_url+model (no chat in
the key) because the cached values are provider/model metadata, not chat
data. The problem was that a context-dependent fail-closed result was stored
globally.

- `cover_style_edit.resolve_edit_route`: `ROUTE_UNVERIFIED` is **not** cached
  while `simulation_enabled()` is true (retry discovery next call). A real
  scoped discovery still caches `image_edits`. Production OFF keeps the old
  "cache honest failure" behaviour.
- `image_capabilities.resolve_capabilities_auto` /
  `resolve_capabilities_verified`: a `None` from `_discover_live` under
  simulation ON is fail-closed and is **not** written to `_DISCOVERY_CACHE`;
  the caller gets a conservative unknown for that call only. A valid scoped
  call discovers and caches the real capabilities. Production OFF keeps the
  existing cache-on-failure behaviour.
- `NanoGPTImageAdapter.discover_models(chat_id=None)` now uses the same
  mechanism for direct catalog calls outside the execution path: with a
  valid chat-matched edit context it returns the synthetic catalog without a
  client; otherwise it raises `SimulationContextLost` (no network).
- No production change when the flag is OFF; no user activation; no limits.

### r3 test results

- RED on pre-fix `c7402146` (detached worktree, updated tests,
  `-k "TestCacheIsolation"`): **3 failed, 4 passed** — route cache poisoned
  (`unverified` after unscoped), capability cache poisoned (conservative
  unknown after unscoped), direct `discover_models` built an `AsyncClient`.
- GREEN on candidate (same selection): **7 passed**.
- `tests/test_image_provider_sim.py`: **64 passed**.
- 10-file related batch: **358 passed** total across two batches
  (213 + 145; one pre-existing repo-wide secret scan deselected; the
  second batch's exit code 1 is the pre-existing `aiosqlite` warning on
  stderr, not a test failure).
- AR-C3 + 9 media/cover suites: **216 passed**.
- OFF-behaviour guards: `test_sim_off_still_caches_unverified_route` and
  `test_sim_off_still_caches_conservative_unknown` pass, proving production
  OFF still caches honest failures.

## 8. Honest gaps / remaining integration

- Level B live Telegram acceptance through the canonical «Тестовая» chat was
  **not** run in this Builder slice. It needs the bot process to run with
  `IMAGE_PROVIDER_SIMULATION_ENABLED=true` and a durable
  `IMAGE_PROVIDER_SIMULATION_STATE` written by the trusted harness/DevOps;
  the provider seams then serve simulated responses. This is server-side
  configuration, not a user path.
- Finance tests exercise the real orchestration
  (`produce_artifact`/`deliver_artifact`, reserve/commit/release call sites)
  with the PG ledger boundary stubbed. A PG-backed integration run remains a
  Reviewer/DevOps step; no real Stars/credits are touched by these tests.
- JPEG output depends on the environment's ffmpeg; without it the simulator
  returns PNG and the test asserts that fallback.
- The simulator does not cover text/vision/embedding/memory/scheduler — by
  design and asserted by static tests.

## 9. IMG-SIM-ISOLATION-01 — ordinary chats never blocked (2026-12-05)

Independent audit 2.58.309–2.58.310 (§1 of
`plans/owner_inputs/2026-12-05-epic-audit-2.md`): with the global
`IMAGE_PROVIDER_SIMULATION_ENABLED=true`, `intercept()` raised
`SimulationContextLost` for every chat that did not match the test context,
so a shared production process could block normal users during a test run.

**Decision first:** no separate simulator process/instance exists (read-only
check: the only `IMAGE_PROVIDER_SIMULATION_*` references are
`config/settings.py`, `services/image_provider_sim.py` and its tests; there is
no launcher/unit/env file that starts a second product process).  The
simulator is activated in the product process by the trusted server flag plus
`activate()`; therefore the in-process split must be explicit and safe.

**New scope contract (`scope_state`, closed set):**

| State | Meaning | Provider |
|---|---|---|
| `off` | server flag OFF | real (unchanged) |
| `simulate` | chat-matched trusted context | simulator |
| `lost` | TEST operation with missing/lost context, or unscoped call | fail closed, no paid call |
| `real` | concrete ordinary user chat | real provider, even with the flag ON |

Test scope is exactly the canonical «Тестовая» chat (`TEST_CHAT_ID`) plus
chats met by an active/durable trusted `SimulationContext`.  A scoped context
for chat A never blocks chat B.  All four provider seams (`generation POST/GET`,
CDN download, edit POST/GET, discovery) use the same decision.  Discovery
calls now thread `chat_id` through `discover_capabilities` so a test edit is
served without a network client while an ordinary chat performs real discovery.

**State isolation added in the same scope:**

- simulated capability/route discovery is never written to the global
  `image_capabilities` / `cover_style_edit` caches (previously only the
  fail-closed `None` was skipped; a simulated success was cached);
- simulated (and fail-closed lost) test operations do not charge the shared
  `global` provider-call cap at the actual reserve seam
  (`worker_budget.reserve_image`, used by `_reserve_or_consume`,
  `_reserve_user_entitlement` and `_cover_charge`) nor teach the adaptive
  media estimator; the journal row carries a `simulated:` marker so
  `release_image` also skips the shared rollback.  The test chat's own
  per-chat quota and the real ledger reserve/commit/release still run;
  ordinary chats keep the shared charge/release exactly as before;
- synthetic pixels remain marked `TEST/SIMULATED`; artifact ids are
  chat-scoped, so no ordinary-user artifact identity is overwritten.

**RED on base `6d1e66862` (detached worktree, updated tests):**

- `test_foreign_chat_generation_uses_real_provider` —
  `reason='simulation_context_lost'`, real client not called.
- `test_scoped_test_context_does_not_block_ordinary_generation` — same.
- `test_flag_on_without_context_ordinary_chat_is_real` — `scope_state` absent.
- `test_ordinary_discovery_capabilities_uses_real_provider` — foreign context
  raised instead of real catalog discovery.
- `test_simulated_budget_skips_global_shared_cap` — scopes were
  `['global', 'chat:-1005778012842']`.
- `test_simulated_discovery_is_not_cached` — synthetic capabilities present in
  the global discovery cache.
- Result: **6 failed** on the exact new assertions.

**R1-B1 fix (review `cc555c74f`, candidate `8fee6c47d`):** the first
candidate skipped the shared `global` charge only in the legacy/paid helpers.
The main `produce_artifact` route still reached
`worker_budget.reserve_image` through `_reserve_or_consume` /
`_reserve_user_entitlement`, and that seam unconditionally incremented
`scope='global'`/`image_calls`.  The skip now lives at the reserve seam
itself; the journal row is marked `simulated:` so release is correct after
context loss.  New tests drive the real `produce_artifact` route (no
`_reserve_or_consume` stub) over the existing in-memory PG stub, for both the
user and per-user entitlement paths.

- **RED on candidate `8fee6c47d`** with the real-path tests: **3 failed,
  3 passed**:
  `test_produce_artifact_simulated_reserve_skips_global` (measured
  `global.image_calls = 1` instead of 0),
  `test_produce_artifact_entitlement_simulated_skips_global` (1 instead of 0),
  `test_simulated_reserve_release_does_not_touch_global` (global row created);
  the two ordinary-chat tests passed.
- **Measured `image_calls` on the fixed candidate** (in-memory PG stub,
  before → after):

| Path | `global` | test chat `chat:<id>` |
|---|---|---|
| simulate, `_reserve_or_consume` | 0 → **0** | 0 → **1** |
| ordinary chat, `_reserve_or_consume` | 0 → **1** | 0 → **1** |
| simulate, `_reserve_user_entitlement` | 0 → **0** | 0 → 0 (per-user design) |
| ordinary chat, `_reserve_user_entitlement` | 0 → **1** | 0 → 0 (per-user design) |

**GREEN on candidate:**

- `tests/test_image_provider_sim.py` — **82 passed** (was 64 on base, 75 at
  the first candidate), exit 0.
- 16 related suites (image generation, AR-C3 edit, CFG-02C isolation, CFG-02A
  quota UI, direct edit derivation, media execution, agentic events,
  action-runtime media, action-runtime reconciliation, shop effect/credits,
  daily/freq limits, extra capabilities, unified request) — **515 passed**.
  The runner sometimes prints the pre-existing `aiosqlite`
  leaked-connection warning on stderr (pytest exit 1 in this harness); all
  assertions passed.
- One unrelated pre-existing failure is recorded separately:
  `test_image_context_memory_round1026.py::test_catalog_counts_unchanged`
  expects 478 `Settings` fields while the unchanged base has 479.  This
  candidate does not modify `config/settings.py`.

**Honest gaps:** the level-B live Telegram run still has to be performed by
Reviewer/DevOps with the bot process started with the flag and a durable
`IMAGE_PROVIDER_SIMULATION_STATE`; this slice proves the in-process split and
level-A contracts.  No paid image generation was made (0 paid calls).  A
fail-closed lost test attempt still consumes the canonical test chat's own
per-chat quota (not the shared cap, not ordinary users).
